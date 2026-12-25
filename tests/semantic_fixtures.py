"""İş kurallarını kontrol etmek için hazırladığım sentetik SQLite verisi ve beklenen sonuçlar."""

import sqlite3
import tempfile
from pathlib import Path

SEMANTIC_SCHEMA = """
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
"""

# 100 ve 101 Türkiye saatinde ay ve yıl değiştiriyor. 1002'ye iki farklı yılda iade ekledim.
SEMANTIC_DATA = """
INSERT INTO categories VALUES (1, 'Elektronik', NULL), (2, 'Telefon', 1), (3, 'Aksesuar', 1);
INSERT INTO customers VALUES
 (1, 'Aktif Müşteri', 'aktif@example.com', 'İstanbul', '2024-01-01', 0),
 (2, 'Silinmiş Müşteri', 'silinmis@example.com', 'Ankara', '2024-01-01', 1);
INSERT INTO products VALUES
 (1, 'Eski Telefon', 2, 120.0, 0, 'pasif ürün'),
 (2, 'Kılıf', 3, 50.0, 1, 'aktif ürün');
INSERT INTO orders VALUES
 (100, 2, '2025-01-31 22:30:00', 'delivered', NULL, 10.0),
 (101, 1, '2024-12-31 22:30:00', 'shipped', NULL, 5.0),
 (102, 1, '2025-03-15 10:00:00', 'delivered', NULL, 0.0),
 (103, 1, '2025-03-20 10:00:00', 'cancelled', NULL, 0.0);
INSERT INTO order_items VALUES
 (1000, 100, 1, 2, 100.0, 10.0),
 (1001, 101, 2, 1, 50.0, 0.0),
 (1002, 102, 2, 3, 50.0, 5.0),
 (1003, 103, 2, 9, 50.0, 0.0);
INSERT INTO returns VALUES
 (1, 1002, '2025-04-10', 1, 'hasarlı', 30.0),
 (2, 1002, '2026-01-10', 1, 'vazgeçtim', 20.0),
 (3, 1000, '2025-02-05', 1, 'hasarlı', 40.0);
"""


def create_semantic_db(directory):
    path = Path(directory) / "semantic.db"
    con = sqlite3.connect(path)
    con.executescript(SEMANTIC_SCHEMA)
    con.executescript(SEMANTIC_DATA)
    con.commit()
    con.close()
    return path


REFERENCE = {
    "february_2025_revenue": 190.0,
    "revenue_2025": 385.0,
    "net_revenue_2025_order_cohort": 295.0,
    "net_revenue_2025_return_date": 315.0,
    "deleted_customer_revenue_2025": 190.0,
    "inactive_product_revenue_2025": 190.0,
    "electronics_revenue_2025": 385.0,
    "march_2025_orders": 2,
}
