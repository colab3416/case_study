"""Model için izinli tablo, sütun ve yabancı anahtar bilgilerini hazırlar."""

from database import REPORT_COLUMNS, open_readonly


def build_schema_context(db_path):
    tables = []
    joins = []
    with open_readonly(db_path) as db:
        for table, allowed in REPORT_COLUMNS.items():
            fields = db.execute("SELECT name, type FROM pragma_table_info(?)", (table,))
            columns = [f"{name} {kind}" for name, kind in fields if name in allowed]
            if columns:
                tables.append(f"{table}({', '.join(columns)})")
            keys = db.execute('SELECT "from", "table", "to" FROM pragma_foreign_key_list(?)', (table,))
            for source, target, key in keys:
                if source in allowed and key in REPORT_COLUMNS.get(target, ()):
                    joins.append(f"{table}.{source} = {target}.{key}")
    return "\n".join(tables + joins)
