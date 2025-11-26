import asyncio
import argparse
import os
from datetime import datetime, timedelta, timezone
import ccxt.async_support as ccxt
import pandas as pd


def parse_args():
    p = argparse.ArgumentParser(description="Fetch OHLCV history from Bybit (public) and save to CSV.")
    p.add_argument("--symbols", type=str, required=True, help="Comma-separated symbols, e.g. BTC/USDT:USDT,ETH/USDT:USDT")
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


async def main():
    args = parse_args()
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    os.makedirs(args.outdir, exist_ok=True)

    since_ms = int((datetime.now(timezone.utc) - timedelta(days=args.days)).timestamp() * 1000)

    exchange = ccxt.bybit({"enableRateLimit": True, "options": {"defaultType": "swap"}})
    try:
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
