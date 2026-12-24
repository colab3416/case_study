import sqlite3
import math
from time import monotonic
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path


@contextmanager
def open_readonly(db_path: str | Path) -> Iterator[sqlite3.Connection]:
    """Projenin inceleme sorguları için salt okunur bir SQLite bağlantısı açar."""
    path = Path(db_path).expanduser().resolve(strict=True)
    with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA query_only = ON")
        connection.execute("PRAGMA trusted_schema = OFF")
        yield connection


# Modelin sorgulayabileceği alanlar. Aynı liste şema bilgisini hazırlarken de kullanılabilir.
REPORT_COLUMNS = {
    "categories": ("category_id", "name", "parent_id"),
    "customers": ("customer_id", "full_name", "city", "signup_date", "is_deleted"),
    "products": ("product_id", "name", "category_id", "list_price", "is_active", "description"),
    "orders": ("order_id", "customer_id", "order_ts", "status", "coupon_code", "shipping_fee"),
    "order_items": ("order_item_id", "order_id", "product_id", "quantity", "unit_price", "discount_amount"),
    "returns": ("return_id", "order_item_id", "return_date", "quantity", "reason", "refund_amount"),
}

REPORT_FUNCTIONS = frozenset("""
    abs avg cast coalesce count date datetime dense_rank ifnull julianday lag lead
    length like lower max min nullif rank round row_number strftime substr sum
    total trim upper
""".split())


class QueryRejected(ValueError):
    """Sorgu, erişim veya kaynak sınırlarından birine takıldı."""


def run_report_query(
    db_path: str | Path, sql: str, *, max_rows: int = 500, timeout_seconds: float = 3.0
) -> tuple[list[str], list[tuple]]:
    """Tek bir rapor sorgusunu çalıştırır ve sütun adlarıyla satırları döndürür."""
    if max_rows < 1 or not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
        raise ValueError("Satır ve süre sınırları pozitif olmalı.")

    denied = False

    def authorize(action, first, second, schema, source):
        nonlocal denied
        if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_RECURSIVE):
            return sqlite3.SQLITE_OK
        # COUNT(*) geçici sorgu sonucunu (CTE) sayarken SQLite şema adı vermez.
        if action == sqlite3.SQLITE_READ and schema is None and second == "" and first not in stored_names:
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_READ and first in REPORT_COLUMNS:
            # SQLite, COUNT(*) için sütun adını boş iletir.
            if schema in ("main", None) and (second == "" or second in REPORT_COLUMNS[first]):
                return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_FUNCTION and second in REPORT_FUNCTIONS:
            return sqlite3.SQLITE_OK
        denied = True
        return sqlite3.SQLITE_DENY

    with open_readonly(db_path) as db:
        stored_names = {row[0] for row in db.execute("SELECT name FROM sqlite_schema")}
        stored_names.update(("sqlite_schema", "sqlite_master", "sqlite_temp_master", "sqlite_temp_schema"))
        deadline = monotonic() + timeout_seconds
        db.execute(f"PRAGMA busy_timeout = {int(timeout_seconds * 1000)}")
        db.set_authorizer(authorize)
        db.set_progress_handler(lambda: int(monotonic() >= deadline), 1000)
        try:
            cursor = db.execute(sql)
            if cursor.description is None:
                raise QueryRejected("Sonuç döndüren bir okuma sorgusu gerekli.")
            rows = cursor.fetchmany(max_rows + 1)
        except sqlite3.DatabaseError as exc:
            if denied:
                raise QueryRejected("Bu işleme veya alana erişim izni yok.") from exc
            if getattr(exc, "sqlite_errorcode", None) == sqlite3.SQLITE_INTERRUPT:
                raise QueryRejected("Sorgu süre sınırını aştı.") from exc
            # pysqlite, ardışık ifadeleri yürütmeyi kendi ayırıcısında reddeder;
            # buradaki tek iş sınıflandırmayı düzeltmektir: çok ifadeli istek
            # onarılabilir bir SQL hatası değil, güvenlik ihlalidir.
            if isinstance(exc, sqlite3.ProgrammingError) and "one statement at a time" in str(exc):
                raise QueryRejected("Tek bir okuma sorgusu gerekli.") from exc
            raise
        if len(rows) > max_rows:
            raise QueryRejected("Sonuç satır sınırını aştı. Sorgunun kapsamını daraltın.")
        return [column[0] for column in cursor.description], [tuple(row) for row in rows]
