import argparse
import sqlite3
from collections import Counter
from pathlib import Path
import sys

# allow imports from repo root
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import config


def load_symbols(db_path: str):
    conn = sqlite3.connect(db_path)
    sig = Counter()
    trd = Counter()
    try:
        cur = conn.execute("SELECT symbol FROM signals")
        sig.update([r[0] for r in cur.fetchall() if r[0]])
        cur = conn.execute("SELECT symbol FROM trades")
        trd.update([r[0] for r in cur.fetchall() if r[0]])
    finally:
        conn.close()
    return sig, trd


def main():
    ap = argparse.ArgumentParser(description="List top symbols from DB by signals/trades.")
    ap.add_argument("--db", default=config.DB_FILE, help="Path to SQLite DB")
    ap.add_argument("--top", type=int, default=10, help="How many symbols to show")
    args = ap.parse_args()

    sig, trd = load_symbols(args.db)
    ignore = set(getattr(config, "IGNORE_LIST", []))

    def print_counter(title, ctr):
        print(f"\n{title}")
        for sym, cnt in ctr.most_common(args.top):
            if sym in ignore:
                continue
            print(f"{sym}: {cnt}")

    print_counter("Top by signals", sig)
    print_counter("Top by trades", trd)

    merged = Counter()
    merged.update(sig)
    merged.update(trd)
    print_counter("Top combined (signals+trades)", merged)

    top_syms = [s for s, _ in merged.most_common(args.top) if s not in ignore]
    if top_syms:
        joined = ",".join(top_syms)
        print(f"\nUse in fetch_history: --symbols \"{joined}\"")


if __name__ == "__main__":
    main()
