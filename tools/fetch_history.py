import asyncio
import argparse
import os
import sys
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
import ccxt.async_support as ccxt
import pandas as pd

# allow imports from repo root
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import config


def parse_args():
    p = argparse.ArgumentParser(description="Fetch OHLCV history from Bybit (public) and save to CSV.")
    p.add_argument("--symbols", type=str, default="", help="Comma-separated symbols, e.g. BTC/USDT:USDT,ETH/USDT:USDT")
    p.add_argument("--from-db", action="store_true", help="Extract unique symbols from DB (signals + trades)")
    p.add_argument("--db", type=str, default=config.DB_FILE, help="Path to SQLite DB (for --from-db)")
    p.add_argument("--timeframe", type=str, default="5m", help="CCXT timeframe, default 5m")
    p.add_argument("--days", type=int, default=30, help="How many recent days to fetch")
    p.add_argument("--limit", type=int, default=1000, help="Max candles per request (CCXT limit)")
    p.add_argument("--outdir", type=str, default="data", help="Output directory")
    return p.parse_args()


async def fetch_symbol(exchange, symbol, timeframe, since_ms, limit):
    all_rows = []
    ts = since_ms
    while True:
        candles = await exchange.fetch_ohlcv(symbol, timeframe=timeframe, since=ts, limit=limit)
        if not candles:
            break
        all_rows.extend(candles)
        ts = candles[-1][0] + 1  # next millisecond
        # stop if less than requested batch (no more data)
        if len(candles) < limit:
            break
    return all_rows


def symbols_from_db(db_path: str):
    conn = sqlite3.connect(db_path)
    symbols = set()
    try:
        for table in ["signals", "trades"]:
            cur = conn.execute(f"SELECT DISTINCT symbol FROM {table}")
            symbols.update([r[0] for r in cur.fetchall() if r[0]])
    finally:
        conn.close()
    # фильтруем игнор-лист
    ignore = set(getattr(config, "IGNORE_LIST", []))
    return sorted([s for s in symbols if s not in ignore])


async def main():
    args = parse_args()
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    if args.from_db:
        symbols = symbols_from_db(args.db)
    if not symbols:
        print("No symbols provided. Use --symbols or --from-db")
        return
    os.makedirs(args.outdir, exist_ok=True)

    since_ms = int((datetime.now(timezone.utc) - timedelta(days=args.days)).timestamp() * 1000)

    exchange = ccxt.bybit({"enableRateLimit": True, "options": {"defaultType": "swap"}})
    try:
        markets = await exchange.load_markets()
        available = set(markets.keys())
        filtered = []
        for s in symbols:
            if s not in available:
                print(f"Skip unknown symbol on Bybit: {s}")
                continue
            filtered.append(s)
        symbols = filtered
        if not symbols:
            print("No valid symbols to fetch after filtering.")
            return
        for symbol in symbols:
            print(f"Fetching {symbol} {args.timeframe} for last {args.days} days...")
            rows = await fetch_symbol(exchange, symbol, args.timeframe, since_ms, args.limit)
            if not rows:
                print(f"No data for {symbol}")
                continue
            df = pd.DataFrame(rows, columns=["time", "open", "high", "low", "close", "volume"])
            df["time"] = pd.to_datetime(df["time"], unit="ms", utc=True)
            out_path = os.path.join(args.outdir, f"{symbol.replace('/','_').replace(':','_')}_{args.timeframe}.csv")
            df.to_csv(out_path, index=False)
            print(f"Saved {len(df)} rows to {out_path}")
    finally:
        await exchange.close()


if __name__ == "__main__":
    asyncio.run(main())
