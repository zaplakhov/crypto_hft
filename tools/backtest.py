import argparse
import glob
import json
import os
import sys
from dataclasses import dataclass
from typing import List, Dict, Any

import numpy as np
import pandas as pd
from pathlib import Path

# allow imports from repo root
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config
from main import ExecutionEngine, ManualTA, RiskManager


@dataclass
class TradeResult:
    pnl: float
    duration: int


def load_candles(files: List[str]) -> Dict[str, pd.DataFrame]:
    out = {}
    for f in files:
        df = pd.read_csv(f, parse_dates=["time"])
        sym = os.path.basename(f).split("_")[0].replace("_", "/") + ":USDT"
        out[sym] = df
    return out


def simulate_symbol(engine: ExecutionEngine, symbol: str, df: pd.DataFrame) -> Dict[str, Any]:
    trades = []
    engine.paper_positions.clear()
    engine.paper_balance = config.PAPER_START_BALANCE
    engine.locked_margin = 0.0

    for i in range(max(50, config.LOOKBACK_CANDLES), len(df)):
        window = df.iloc[: i + 1]
        price = window["close"].iloc[-1]
        percentage = (price - window["close"].iloc[-2]) / window["close"].iloc[-2] * 100

        # re-use analyze bits: volume spike proxy by quoteVolume ~ volume*close
        quote_volume = window["volume"].iloc[-1] * price
        vol_delta = quote_volume - window["volume"].iloc[-2] * window["close"].iloc[-2]

        is_volume_spike = vol_delta > config.SPIKE_THRESHOLD_USDT
        is_price_spike = percentage > getattr(config, "PRICE_JUMP_PERCENT", 0.2)
        if not ((is_volume_spike or is_price_spike) and percentage > 0):
            continue

        # risk + trend + rsi
        rsi = ManualTA.calculate_rsi(window["close"]).iloc[-1]
        atr = ManualTA.calculate_atr(window).iloc[-1]
        plan = RiskManager.calculate_trade_plan(price, atr)

        class Dummy:
            async def send_alert(self, *args, **kwargs): return None
        engine.notifier = Dummy()
        engine.storage = type("S", (), {"log_signal": lambda *a, **k: None, "log_trade_open": lambda *a, **k: None, "log_trade_close": lambda *a, **k: None})

        async def open_and_monitor():
            ok = await engine.execute_trade(symbol, plan, price)
            if not ok:
                return
            # simulate forward until tp/sl/timeout
            start_idx = i
            ttl = config.TIMEOUT_MINUTES * 60
            start_time = window["time"].iloc[-1]
            for j in range(i + 1, len(df)):
                cur_price = df["close"].iloc[j]
                # patch time
                pos = engine.paper_positions.get(symbol)
                if not pos:
                    break
                pos["start_time"] = start_time.timestamp()
                # craft tickers
                tickers = {symbol: {"last": cur_price}}
                await engine.monitor_paper_positions(tickers)
                if symbol not in engine.paper_positions:
                    break
                if ttl > 0 and (df["time"].iloc[j] - start_time).total_seconds() >= ttl:
                    await engine._finalize_position(symbol, cur_price, "⚠️ TIMEOUT CLOSE", "timeout")
                    break
            # record balance change
        import asyncio
        asyncio.run(open_and_monitor())

    equity = engine.paper_balance + engine.locked_margin
    return {
        "equity": equity,
        "balance": engine.paper_balance,
        "locked": engine.locked_margin,
        "open_positions": len(engine.paper_positions),
    }


def main():
    ap = argparse.ArgumentParser(description="Simple offline backtest using saved OHLCV CSVs.")
    ap.add_argument("--data-glob", default="data/*_5m.csv", help="Glob for CSV files")
    ap.add_argument("--report", default="report.json", help="Where to save summary")
    args = ap.parse_args()

    files = glob.glob(args.data_glob)
    if not files:
        print("No data files found. Run tools/fetch_history.py first.")
        return
    dfs = load_candles(files)

    results = {}
    for sym, df in dfs.items():
        engine = ExecutionEngine(exchange=None, notifier=None, storage=None)
        res = simulate_symbol(engine, sym, df)
        results[sym] = res
        print(f"{sym}: balance={res['balance']:.2f}, equity={res['equity']:.2f}, open={res['open_positions']}")

    with open(args.report, "w") as f:
        json.dump(results, f, indent=2)
    print(f"Saved report to {args.report}")


if __name__ == "__main__":
    main()
