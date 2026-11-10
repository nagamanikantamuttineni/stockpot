"""One-time copy of your existing SQLite data into the MySQL database.

Run from the project folder:   python copy_sqlite_to_mysql.py

It reads the SQLite file named by db_path in settings.json and the MySQL
details from the same file. It only copies into an empty MySQL database,
so it can't overwrite or duplicate anything. The SQLite file is left as it is.
"""
import sqlite3
import sys
from pathlib import Path

from stockpot.data.mysql_database import MySQLDatabase
from stockpot.errors import DatabaseError
from stockpot.settings import Settings

# Parents before children, so every foreign key points at a row that exists.
TABLES = [
    "category", "supplier", "ingredient", "stock_transaction",
    "monthly_budget", "staff", "shift",
]


def main() -> int:
    settings = Settings.load()
    source = Path(settings.db_path)
    if not source.exists():
        print(f"No SQLite file at {source}, so there is nothing to copy.")
        return 0

    src = sqlite3.connect(source)
    src.row_factory = sqlite3.Row
    dst = MySQLDatabase(
        host=settings.mysql_host, port=settings.mysql_port, user=settings.mysql_user,
        password=settings.mysql_password, database=settings.mysql_database,
    )
    try:
        dst.initialize()  # creates the MySQL tables if they aren't there yet
    except DatabaseError as exc:
        print(exc)
        return 1

    # Only the 7 starter categories may exist; anything else means data is already there.
    for table in TABLES[1:]:
        n = dst.connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        if n:
            print(f"MySQL already has data in '{table}', so nothing was copied.")
            return 1

    with dst.transaction() as c:  # all or nothing
        c.execute("DELETE FROM category")  # replaced by your own categories below
        for table in TABLES:
            rows = src.execute(f"SELECT * FROM {table}").fetchall()
            if not rows:
                continue
            cols = rows[0].keys()
            marks = ", ".join("?" * len(cols))
            sql = f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({marks})"
            for row in rows:
                c.execute(sql, tuple(row))  # keeps the original IDs
            print(f"{table}: {len(rows)} rows copied")
    print("Done. StockPot will now use MySQL.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
