import argparse
import sqlite3
from pathlib import Path
import sys

import psycopg

# allow imports from repo root
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config
from storage_pg import build_conninfo, PGStorage


TABLES = ["signals", "trades", "logs", "health"]


def fetch_all_sqlite(db_path: str, table: str):
    conn = sqlite3.connect(db_path)
    try:
        cur = conn.execute(f"SELECT * FROM {table}")
        cols = [d[0] for d in cur.description]
        rows = cur.fetchall()
        return cols, rows
    finally:
        conn.close()


def copy_to_pg(pg_conn, table: str, cols, rows):
    if not rows:
        return 0
    placeholders = ", ".join(["%s"] * len(cols))
    cols_sql = ", ".join(cols)
    with pg_conn.cursor() as cur:
        cur.executemany(
            f"INSERT INTO {table} ({cols_sql}) VALUES ({placeholders})",
            rows
        )
    return len(rows)


def main():
    ap = argparse.ArgumentParser(description="Migrate data from SQLite to PostgreSQL.")
    ap.add_argument("--sqlite", default="bot_storage.sqlite", help="Path to SQLite DB")
    ap.add_argument("--dsn", default=None, help="Postgres DSN (optional, overrides config)")
    args = ap.parse_args()

    conninfo = args.dsn or build_conninfo(config)
    # ensure schema exists
    PGStorage(config)
    pg_conn = psycopg.connect(conninfo, autocommit=True)

    migrated = {}
    try:
        for table in TABLES:
            cols, rows = fetch_all_sqlite(args.sqlite, table)
            count = copy_to_pg(pg_conn, table, cols, rows)
            migrated[table] = count
            print(f"{table}: migrated {count} rows")
    finally:
        pg_conn.close()

    print("Done. Summary:", migrated)


if __name__ == "__main__":
    main()
