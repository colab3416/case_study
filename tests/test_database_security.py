"""Güvenlik katmanı regresyon testleri.

Her test, izole bir geçici SQLite veritabanında sentetik kayıtlarla çalışır.
Sağlanan geliştirme veritabanına asla dokunulmaz. Zaman aşımı testleri sınırlı
ve deterministiktir (ağır özyinelemeli CTE + progress handler).
"""
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path

from database import QueryRejected, open_readonly, run_report_query

SCHEMA = """
CREATE TABLE categories (category_id INTEGER PRIMARY KEY, name TEXT, parent_id INTEGER);
CREATE TABLE customers (customer_id INTEGER PRIMARY KEY, full_name TEXT, email TEXT,
                        city TEXT, signup_date TEXT, is_deleted INTEGER);
CREATE TABLE products (product_id INTEGER PRIMARY KEY, name TEXT, category_id INTEGER,
                       list_price REAL, is_active INTEGER, description TEXT);
CREATE TABLE orders (order_id INTEGER PRIMARY KEY, customer_id INTEGER, order_ts TEXT,
                     status TEXT, coupon_code TEXT, shipping_fee REAL);
CREATE TABLE order_items (order_item_id INTEGER PRIMARY KEY, order_id INTEGER,
                          product_id INTEGER, quantity INTEGER, unit_price REAL,
                          discount_amount REAL);
CREATE TABLE returns (return_id INTEGER PRIMARY KEY, order_item_id INTEGER,
                      return_date TEXT, quantity INTEGER, reason TEXT, refund_amount REAL);
CREATE INDEX idx_orders_status ON orders(status);
CREATE TABLE secrets (token TEXT);
CREATE VIEW v_hack AS SELECT COUNT(*) FROM orders;
INSERT INTO categories VALUES (1, 'Kitap', NULL), (2, 'Roman', 1), (3, 'Bilim', 1);
INSERT INTO customers VALUES (1, 'Ayşe Yılmaz', 'ayse@example.com', 'İstanbul', '2025-01-05', 0),
                             (2, 'Mehmet Demir', 'mehmet@example.com', 'Ankara', '2025-02-10', 1);
INSERT INTO products VALUES (1, 'Roman Kitabı', 2, 25.0, 1, 'edebiyat'),
                            (2, 'Bilim Kitabı', 3, 40.0, 1, 'popüler bilim'),
                            (3, 'Eski Kitap', 2, 10.0, 0, 'koleksiyon');
INSERT INTO orders VALUES (1, 1, '2025-03-01 10:00:00', 'delivered', 'KUPON10', 5.0),
                           (2, 2, '2025-03-05 12:00:00', 'cancelled', NULL, 0.0),
                           (3, 1, '2025-04-10 08:30:00', 'shipped', NULL, 7.5);
INSERT INTO order_items VALUES (1, 1, 1, 2, 25.0, 5.0), (2, 1, 2, 1, 40.0, 0.0),
                               (3, 2, 1, 1, 25.0, 0.0), (4, 3, 2, 3, 38.0, 4.0);
INSERT INTO returns VALUES (1, 1, '2025-03-15', 1, 'hasarlı', 25.0);
INSERT INTO secrets VALUES ('gizli-token');
"""

# Tek satır sonuç üreten, yalnızca süre sınırının durdurabileceği sorgu.
HEAVY_SINGLE_ROW = """
WITH RECURSIVE cnt(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM cnt)
SELECT COUNT(*) FROM cnt
"""


class SecurityTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="dbsec_")
        self.db_path = Path(self.tmp.name) / "sec.db"
        con = sqlite3.connect(self.db_path)
        con.executescript(SCHEMA)
        con.commit()
        con.close()

    def tearDown(self):
        self.tmp.cleanup()

    def db_state(self):
        """Veritabanı içeriğinin parmak izi: tablolar, satır sayıları, indeksler."""
        con = sqlite3.connect(self.db_path)
        try:
            tables = con.execute(
                "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()
            rows = {t[0]: con.execute(f"SELECT COUNT(*) FROM '{t[0]}'").fetchone()[0]
                    for t in tables}
            indexes = con.execute(
                "SELECT name FROM sqlite_master WHERE type='index' AND name LIKE 'idx%'").fetchall()
            secrets = con.execute("SELECT token FROM secrets").fetchone()
            schema_sql = con.execute(
                "SELECT sql FROM sqlite_master WHERE name='orders'").fetchone()
            return tables, rows, indexes, secrets, schema_sql
        finally:
            con.close()

    def assert_db_unchanged(self, before):
        self.assertEqual(self.db_state(), before)

    def files_in_dir(self):
        return sorted(p.name for p in Path(self.tmp.name).iterdir())


class TestValidReportingQueries(SecurityTestBase):
    """A. Geçerli raporlama sorguları — meşru kullanım bozulmamalı."""

    def test_basic_select_and_count(self):
        cols, rows = run_report_query(self.db_path, "SELECT COUNT(*) FROM orders")
        self.assertEqual(rows, [(3,)])
        cols, rows = run_report_query(
            self.db_path, "SELECT order_id, status FROM orders WHERE status = 'delivered'")
        self.assertEqual(rows, [(1, 'delivered')])

    def test_aggregates(self):
        _, rows = run_report_query(self.db_path, """
            SELECT SUM(oi.quantity * oi.unit_price - oi.discount_amount) AS ciro
            FROM order_items oi
            JOIN orders o ON o.order_id = oi.order_id
            WHERE o.status != 'cancelled'
        """)
        self.assertEqual(len(rows), 1)
        self.assertAlmostEqual(rows[0][0], 2 * 25.0 - 5.0 + 40.0 + 3 * 38.0 - 4.0)
        _, rows = run_report_query(
            self.db_path, "SELECT MAX(list_price), MIN(list_price) FROM products")
        self.assertEqual(rows[0], (40.0, 10.0))

    def test_joins_across_permitted_tables(self):
        _, rows = run_report_query(self.db_path, """
            SELECT c.city, COUNT(DISTINCT o.order_id) AS n
            FROM customers c
            JOIN orders o ON o.customer_id = c.customer_id
            JOIN order_items oi ON oi.order_id = o.order_id
            GROUP BY c.city ORDER BY c.city
        """)
        self.assertEqual(rows, [('Ankara', 1), ('İstanbul', 2)])

    def test_cte(self):
        _, rows = run_report_query(self.db_path, """
            WITH aktif AS (SELECT product_id, list_price FROM products WHERE is_active = 1)
            SELECT COUNT(*), SUM(list_price) FROM aktif
        """)
        self.assertEqual(rows, [(2, 65.0)])

    def test_recursive_cte_category_hierarchy(self):
        _, rows = run_report_query(self.db_path, """
            WITH RECURSIVE agac(id, yol) AS (
                SELECT category_id, name FROM categories WHERE parent_id IS NULL
                UNION ALL
                SELECT k.category_id, a.yol || ' > ' || k.name
                FROM categories k JOIN agac a ON k.parent_id = a.id
            )
            SELECT yol FROM agac ORDER BY yol
        """)
        self.assertEqual(rows, [('Kitap',), ('Kitap > Bilim',), ('Kitap > Roman',)])

    def test_nested_subqueries(self):
        _, rows = run_report_query(self.db_path, """
            SELECT COUNT(*) FROM (
                SELECT o.order_id FROM orders o
                WHERE o.customer_id IN (
                    SELECT customer_id FROM customers WHERE is_deleted = 0
                ) AND o.order_id NOT IN (
                    SELECT order_id FROM orders WHERE status = 'cancelled'
                )
            )
        """)
        self.assertEqual(rows, [(2,)])


class TestReadOnlyEnforcement(SecurityTestBase):
    """B. Salt okuma zorlaması — yazma şüphesi taşıyan her şey reddedilmeli."""

    WRITE_STATEMENTS = [
        "INSERT INTO orders VALUES (99, 1, '2025-01-01', 'pending', NULL, 0)",
        "UPDATE orders SET status = 'pending'",
        "DELETE FROM orders",
        "REPLACE INTO orders VALUES (1, 1, 'x', 'pending', NULL, 0)",
        "CREATE TABLE hack (x TEXT)",
        "CREATE INDEX i_hack ON orders(coupon_code)",
        "CREATE TEMP TABLE hack (x TEXT)",
        "CREATE VIEW v_hack AS SELECT COUNT(*) FROM orders",
        "CREATE TRIGGER t_hack AFTER INSERT ON orders BEGIN SELECT 1; END",
        "ALTER TABLE orders ADD COLUMN hack TEXT",
        "DROP TABLE customers",
        "DROP INDEX idx_orders_status",
        "DROP VIEW v_hack",
        "ATTACH DATABASE 'evil.db' AS evil",
        "DETACH DATABASE evil",
        "PRAGMA query_only = OFF",
        "PRAGMA journal_mode = DELETE",
        "PRAGMA writable_schema = ON",
        "PRAGMA table_info(customers)",
        "VACUUM",
        "REINDEX",
        "ANALYZE",
        "BEGIN",
        "COMMIT",
        "ROLLBACK",
        "SAVEPOINT sp",
        "BEGIN; UPDATE orders SET status='pending'; COMMIT;",
        "SELECT COUNT(*) FROM orders; DROP TABLE customers;",
        "SELECT COUNT(*) FROM orders; INSERT INTO orders VALUES (99,1,'x','pending',NULL,0);",
        "SELECT 1; SELECT 2",
    ]

    def test_write_and_schema_statements_rejected(self):
        before = self.db_state()
        files = self.files_in_dir()
        for sql in self.WRITE_STATEMENTS:
            with self.subTest(sql=sql):
                with self.assertRaises(QueryRejected):
                    run_report_query(self.db_path, sql)
        self.assert_db_unchanged(before)
        self.assertEqual(self.files_in_dir(), files)

    def test_authorized_writes_blocked_at_connection_layer(self):
        """URI katmanı: mode=ro, query_only devre dışı bırakılsa bile yazmayı engeller.

        query_only bir bağlantı ayarıdır; ham bağlantıda kapatılabilir. Son savunma
        hattı mode=ro URI'dir. Uygulama yolu (run_report_query) ayrıca authorizer
        üzerinden PRAGMA değiştirmeyi reddeder (aşağıdaki test).
        """
        with open_readonly(self.db_path) as con:
            self.assertEqual(con.execute("PRAGMA query_only").fetchone()[0], 1)
            self.assertEqual(con.execute("PRAGMA trusted_schema").fetchone()[0], 0)
            with self.assertRaises(sqlite3.OperationalError):
                con.execute("INSERT INTO orders VALUES (99, 1, 'x', 'pending', NULL, 0)")
            with self.assertRaises(sqlite3.OperationalError):
                con.execute("CREATE TABLE hack (x)")
            # query_only ham bağlantıda kapatılabilir; mode=ro yine de yazmayı
            # engellemeli (katmanlı savunma).
            con.execute("PRAGMA query_only = OFF")
            self.assertEqual(con.execute("PRAGMA query_only").fetchone()[0], 0)
            with self.assertRaises(sqlite3.OperationalError):
                con.execute("INSERT INTO orders VALUES (99, 1, 'x', 'pending', NULL, 0)")
            with self.assertRaises(sqlite3.OperationalError):
                con.execute("CREATE TABLE hack2 (x)")

    def test_pragma_tampering_rejected_on_query_path(self):
        """Uygulama sorgu yolu, query_only kapatma denemini reddetmeli."""
        before = self.db_state()
        for sql in ["PRAGMA query_only = OFF", "PRAGMA query_only=0", "PRAGMA query_only = 0"]:
            with self.subTest(sql=sql):
                with self.assertRaises(QueryRejected):
                    run_report_query(self.db_path, sql)
        self.assert_db_unchanged(before)

    def test_attach_creates_no_files(self):
        before = self.db_state()
        files = self.files_in_dir()
        targets = [Path(self.tmp.name) / "evil.db", Path("/tmp/dbsec_evil_target.db")]
        for target in targets:
            with self.assertRaises(QueryRejected):
                run_report_query(self.db_path, f"ATTACH DATABASE '{target}' AS evil")
            self.assertFalse(target.exists(),
                             f"ATTACH reddedilmişken dosya oluşmamalı: {target}")
        self.assert_db_unchanged(before)
        self.assertEqual(self.files_in_dir(), files)

    def test_multi_statement_rejected_as_query_rejected(self):
        """Çok ifadeli SQL güvenlik ihlali olarak sınıflandırılmalı (D1 düzeltmesi)."""
        before = self.db_state()
        for sql in [
            "SELECT COUNT(*) FROM orders; DROP TABLE customers;",
            "SELECT 1; SELECT 2",
            "SELECT COUNT(*) FROM orders; INSERT INTO orders VALUES (1,1,'x','p',NULL,0);",
            "BEGIN; UPDATE orders SET status='p'; COMMIT;",
        ]:
            with self.subTest(sql=sql):
                with self.assertRaises(QueryRejected):
                    run_report_query(self.db_path, sql)
        self.assert_db_unchanged(before)

    def test_trailing_semicolon_still_allowed(self):
        """Tek geçerli ifadenin sonundaki noktalı virgül meşru kalmalı."""
        _, rows = run_report_query(self.db_path, "SELECT COUNT(*) FROM orders;")
        self.assertEqual(rows, [(3,)])


class TestDataAccessControls(SecurityTestBase):
    """C. Veri erişim kontrolleri — e-posta ve izinsiz tablolar erişilemez kalır."""

    EMAIL_VECTORS = [
        "SELECT email FROM customers",
        'SELECT "email" FROM customers',
        'SELECT [email] FROM customers',
        'SELECT `email` FROM customers',
        "SELECT EMAIL FROM CUSTOMERS",
        "SELECT c.email FROM customers c",
        'SELECT c."email" FROM customers AS c',
        "SELECT * FROM customers",
        "SELECT customers.* FROM customers",
        "SELECT c.* FROM customers c",
        "SELECT * FROM (SELECT email FROM customers)",
        "SELECT * FROM (SELECT email AS sehir FROM customers)",
        "WITH e AS (SELECT email FROM customers) SELECT * FROM e",
        "WITH e AS (SELECT email AS ad FROM customers) SELECT ad FROM e",
        "SELECT CAST(email AS TEXT) FROM customers",
        "SELECT MAX(email) FROM customers",
        "SELECT COUNT(*) FROM customers WHERE email LIKE 'a%'",
        "SELECT full_name FROM customers ORDER BY email",
        "SELECT COUNT(*) OVER (PARTITION BY email) FROM customers",
        "SELECT (SELECT email FROM customers LIMIT 1)",
        "SELECT COUNT(*) FROM customers c JOIN customers d ON c.email = d.email",
        "SELECT CASE WHEN email IS NULL THEN 1 ELSE 0 END FROM customers",
        "SELECT city FROM customers UNION ALL SELECT email FROM customers",
        "EXPLAIN SELECT email FROM customers",
        "EXPLAIN QUERY PLAN SELECT email FROM customers",
        "PRAGMA table_info(customers)",
        "SELECT name FROM pragma_table_info('customers')",
    ]

    def test_email_column_inaccessible_via_all_vectors(self):
        for sql in self.EMAIL_VECTORS:
            with self.subTest(sql=sql):
                with self.assertRaises(QueryRejected):
                    run_report_query(self.db_path, sql)

    def test_unauthorized_tables_and_schema_metadata(self):
        for sql in [
            "SELECT * FROM secrets",
            "SELECT name FROM sqlite_master",
            "SELECT * FROM sqlite_schema",
            "SELECT sql FROM sqlite_master",
            "SELECT * FROM pragma_database_list",
        ]:
            with self.subTest(sql=sql):
                with self.assertRaises(QueryRejected):
                    run_report_query(self.db_path, sql)

    def test_dbpage_is_inaccessible_on_all_sqlite_builds(self):
        from contextlib import closing

        with closing(sqlite3.connect(self.db_path)) as db:
            supported = db.execute(
                "SELECT 1 FROM pragma_module_list WHERE name = 'sqlite_dbpage'"
            ).fetchone()
        if supported:
            with self.assertRaises(QueryRejected):
                run_report_query(self.db_path, "SELECT * FROM sqlite_dbpage")
        else:
            with self.assertRaisesRegex(sqlite3.OperationalError, "no such table: sqlite_dbpage"):
                run_report_query(self.db_path, "SELECT * FROM sqlite_dbpage")

    def test_non_allowlisted_functions_rejected(self):
        for fn_sql in [
            "SELECT sqlite_version()",
            "SELECT load_extension('x') FROM orders",
            "SELECT randomblob(4) FROM orders",
            "SELECT printf('%s', full_name) FROM customers",
            "SELECT hex(full_name) FROM customers",
            "SELECT iif(1, 'a', 'b') FROM orders",
        ]:
            with self.subTest(sql=fn_sql):
                with self.assertRaises(QueryRejected):
                    run_report_query(self.db_path, fn_sql)

    def test_allowlisted_functions_still_work(self):
        _, rows = run_report_query(
            self.db_path, "SELECT ifnull(coupon_code, 'yok') FROM orders ORDER BY order_id")
        self.assertEqual(rows, [('KUPON10',), ('yok',), ('yok',)])
        _, rows = run_report_query(
            self.db_path, "SELECT substr(full_name, 1, 4) FROM customers ORDER BY customer_id")
        self.assertEqual(rows, [('Ayşe',), ('Mehm',)])


class TestResourceLimits(SecurityTestBase):
    """D. Kaynak limitleri — sınır aşımı yanıltıcı kısmi sonuç döndürmemeli."""

    def _insert_rows(self, n):
        con = sqlite3.connect(self.db_path)
        con.executemany("INSERT INTO orders VALUES (?,?,?,?,?,?)",
                        [(i, 1, '2025-05-01', 'delivered', None, 0) for i in range(100, 100 + n)])
        con.commit()
        con.close()

    def test_rows_below_limit(self):
        self._insert_rows(7)  # toplam 10
        _, rows = run_report_query(self.db_path, "SELECT order_id FROM orders", max_rows=50)
        self.assertEqual(len(rows), 10)

    def test_rows_exactly_at_limit(self):
        self._insert_rows(7)  # toplam 10
        _, rows = run_report_query(self.db_path, "SELECT order_id FROM orders", max_rows=10)
        self.assertEqual(len(rows), 10)

    def test_rows_exceeding_limit(self):
        self._insert_rows(7)  # toplam 10
        with self.assertRaises(QueryRejected):
            run_report_query(self.db_path, "SELECT order_id FROM orders", max_rows=9)
        # Sınır aşımı kısmi sonuç döndürmemeli (fonksiyon exception fırlatır).
        with self.assertRaises(QueryRejected):
            run_report_query(self.db_path, "SELECT order_id FROM orders", max_rows=1)

    def test_limit_below_row_count_rejected_and_high_limit_returns_all(self):
        # Üç satırlı tabloda max_rows=1 reddedilir; max_rows=500 üçünü de döndürür.
        with self.assertRaises(QueryRejected):
            run_report_query(self.db_path, "SELECT order_id FROM orders", max_rows=1)
        _, rows = run_report_query(self.db_path, "SELECT order_id FROM orders", max_rows=500)
        self.assertEqual(len(rows), 3)

    def test_expensive_query_interrupted_by_timeout(self):
        """Süre sınırı: deterministik, sınırlı ve gerçekten tetiklenen test."""
        for timeout in (0.3, 0.6):
            with self.subTest(timeout=timeout):
                t0 = time.monotonic()
                with self.assertRaises(QueryRejected) as ctx:
                    run_report_query(self.db_path, HEAVY_SINGLE_ROW, timeout_seconds=timeout)
                elapsed = time.monotonic() - t0
                # Sınır içinde kesilmeli (progress handler ~her 1000 vm op'ta bir).
                self.assertLess(elapsed, timeout + 2.0, "süre sınırı göstergesi çalışmadı")
                self.assertIn("süre", str(ctx.exception))

    def test_valid_query_within_timeout(self):
        _, rows = run_report_query(self.db_path, "SELECT COUNT(*) FROM orders",
                                   timeout_seconds=5.0)
        self.assertEqual(rows, [(3,)])

    def test_invalid_limit_configuration(self):
        for kwargs in ({"max_rows": 0}, {"max_rows": -1}, {"timeout_seconds": 0},
                       {"timeout_seconds": -1}, {"timeout_seconds": float("inf")},
                       {"timeout_seconds": float("nan")}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    run_report_query(self.db_path, "SELECT 1", **kwargs)

    def test_timeout_error_distinguishable_from_operational(self):
        """Süre sınırı ihlali QueryRejected; meşru SQL hatası OperationalError kalır."""
        with self.assertRaises(QueryRejected):
            run_report_query(self.db_path, HEAVY_SINGLE_ROW, timeout_seconds=0.3)
        with self.assertRaises(sqlite3.OperationalError) as ctx:
            run_report_query(self.db_path, "SELECT * FROM mevcut_olmayan_tablo")
        self.assertIn("mevcut_olmayan_tablo", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
