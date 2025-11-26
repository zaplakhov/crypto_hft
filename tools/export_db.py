import argparse
import os
import sys
import sqlite3
import pandas as pd
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config


def export_table(conn, table, outdir):
    df = pd.read_sql_query(f"SELECT * FROM {table}", conn)
    path = os.path.join(outdir, f"{table}.csv")
    df.to_csv(path, index=False)
    print(f"{table}: {len(df)} rows -> {path}")


def main():
    ap = argparse.ArgumentParser(description="Export SQLite tables to CSV for analysis.")
    ap.add_argument("--db", default=config.DB_FILE, help="Path to SQLite DB")
    ap.add_argument("--outdir", default="exports", help="Output directory")
    args = ap.parse_args()

    os.makedirs(args.outdir, exist_ok=True)
    conn = sqlite3.connect(args.db)
    try:
        for table in ["signals", "trades", "logs"]:
            export_table(conn, table, args.outdir)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
