"""Veritabanını ilk incelemede kullandığım araç. Şemayı, ilişkileri ve satış özetini gösterir."""

import argparse
import sqlite3
from pathlib import Path

from database import open_readonly


def print_schema(db: sqlite3.Connection) -> None:
    tables = db.execute("""
        SELECT name FROM sqlite_schema
        WHERE type = 'table' AND name NOT GLOB 'sqlite_*'
        ORDER BY name
    """)
    for (table,) in tables:
        identifier = '"' + table.replace('"', '""') + '"'
        count = db.execute(f"SELECT COUNT(*) FROM {identifier}").fetchone()[0]
        columns = db.execute("SELECT name FROM pragma_table_info(?)", (table,))
        print(f"{table} ({count} kayıt) | " + ", ".join(name for (name,) in columns))
        relations = db.execute(
            'SELECT "from", "table", "to" FROM pragma_foreign_key_list(?)', (table,)
        )
        for column, target_table, target_column in relations:
            print(f"  {column} -> {target_table}.{target_column}")


def print_sales_profile(db: sqlite3.Connection) -> None:
    print("\nSipariş durumları")
    for status, count in db.execute("""
        SELECT status, COUNT(*) FROM orders GROUP BY status ORDER BY COUNT(*) DESC
    """):
        print(f"  {status}: {count}")

    first, last, changed_month = db.execute("""
        SELECT MIN(datetime(order_ts, '+3 hours')),
               MAX(datetime(order_ts, '+3 hours')),
               COUNT(*) FILTER (
                   WHERE strftime('%Y-%m', order_ts) <> strftime('%Y-%m', order_ts, '+3 hours')
               )
        FROM orders
    """).fetchone()
    if first is not None:
        print(f"\nSipariş dönemi (Türkiye saati): {first} / {last}")
    print(f"Türkiye saatinde ayı değişen siparişler: {changed_month}")

    print("\nYıllık ciro (TL)")
    for year, revenue in db.execute("""
        SELECT strftime('%Y', o.order_ts, '+3 hours') AS year,
               ROUND(SUM(i.quantity * i.unit_price - i.discount_amount), 2)
        FROM orders AS o
        JOIN order_items AS i ON i.order_id = o.order_id
        WHERE o.status <> 'cancelled'
        GROUP BY year ORDER BY year
    """):
        print(f"  {year}: {revenue:.2f}")


def main() -> None:
    parser = argparse.ArgumentParser(description="E-ticaret veritabanının şema ve satış özeti")
    parser.add_argument("--db", type=Path, required=True, help="SQLite dosyasının yolu")
    args = parser.parse_args()
    try:
        with open_readonly(args.db) as db:
            print_schema(db)
            print_sales_profile(db)
    except (OSError, sqlite3.Error) as exc:
        parser.exit(1, f"Veritabanı incelenemedi: {exc}\n")


if __name__ == "__main__":
    main()
