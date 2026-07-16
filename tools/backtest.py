import argparse
import glob
import json
import os
import sys
from dataclasses import dataclass
from itertools import product
from pathlib import Path
from typing import Any, Dict, Iterable, List

import pandas as pd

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


def max_drawdown(equity_curve: List[float]) -> float:
    peak = equity_curve[0] if equity_curve else 0.0
    max_dd = 0.0
    for eq in equity_curve:
        peak = max(peak, eq)
        dd = (peak - eq) / peak if peak else 0.0
        max_dd = max(max_dd, dd)
    return max_dd


def simulate_symbol(engine: ExecutionEngine, symbol: str, df: pd.DataFrame) -> Dict[str, Any]:
    trades = []
    engine.paper_positions.clear()
    engine.paper_balance = config.PAPER_START_BALANCE
    engine.locked_margin = 0.0
    equity_curve = [engine.paper_balance + engine.locked_margin]

    class StorageStub:
        def __init__(self):
            self.closes = []

        def log_signal(self, *a, **k):
            return None

        def log_trade_open(self, *a, **k):
            return None

        def log_trade_close(self, **kwargs):
            self.closes.append(kwargs)

    storage_stub = StorageStub()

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
            async def send_alert(self, *args, **kwargs):
                return None

        engine.notifier = Dummy()
        engine.storage = storage_stub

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
                pos = next(
                    (p for p in engine.paper_positions.values() if p["symbol"] == symbol),
                    None,
                )
                if not pos:
                    break
                pos["start_time"] = start_time.timestamp()
                # craft tickers
                tickers = {symbol: {"last": cur_price}}
                await engine.monitor_paper_positions(tickers)
                equity_curve.append(engine.paper_balance + engine.locked_margin)
                if not any(p["symbol"] == symbol for p in engine.paper_positions.values()):
                    break
                if ttl > 0 and (df["time"].iloc[j] - start_time).total_seconds() >= ttl:
                    pid_to_close = next(
                        (k for k, p in engine.paper_positions.items() if p["symbol"] == symbol),
                        None,
                    )
                    if pid_to_close is not None:
                        await engine._finalize_position(pid_to_close, cur_price, "⚠️ TIMEOUT CLOSE", "timeout")
                    equity_curve.append(engine.paper_balance + engine.locked_margin)
                    break

        import asyncio

        asyncio.run(open_and_monitor())

    equity = engine.paper_balance + engine.locked_margin
    closes = storage_stub.closes
    wins = sum(1 for c in closes if str(c.get("result", "")).startswith("✅"))
    losses = sum(1 for c in closes if str(c.get("result", "")).startswith("❌"))
    total = len(closes)
    winrate = (wins / total * 100) if total else 0.0
    dd = max_drawdown(equity_curve)
    return {
        "equity": equity,
        "balance": engine.paper_balance,
        "locked": engine.locked_margin,
        "open_positions": len(engine.paper_positions),
        "trades": total,
        "wins": wins,
        "losses": losses,
        "winrate": winrate,
        "max_drawdown_pct": dd * 100,
    }


def override_params(params: Dict[str, Any]):
    backup = {}
    for k, v in params.items():
        if hasattr(config, k):
            backup[k] = getattr(config, k)
            setattr(config, k, v)
    return backup


def restore_params(backup: Dict[str, Any]):
    for k, v in backup.items():
        setattr(config, k, v)


def grid_search(dfs: Dict[str, pd.DataFrame], grid: Dict[str, Iterable]) -> List[Dict[str, Any]]:
    keys = list(grid.keys())
    combos = [dict(zip(keys, vals)) for vals in product(*grid.values())]
    results = []
    for idx, combo in enumerate(combos, start=1):
        backup = override_params(combo)
        try:
            agg = {"equity": 0.0, "trades": 0, "wins": 0, "losses": 0, "max_dd": 0.0}
            per_sym = {}
            for sym, df in dfs.items():
                engine = ExecutionEngine(exchange=None, notifier=None, storage=None)
                res = simulate_symbol(engine, sym, df)
                per_sym[sym] = res
                agg["equity"] += res["equity"]
                agg["trades"] += res["trades"]
                agg["wins"] += res["wins"]
                agg["losses"] += res["losses"]
                agg["max_dd"] = max(agg["max_dd"], res["max_drawdown_pct"])
            total = agg["trades"]
            winrate = (agg["wins"] / total * 100) if total else 0.0
            results.append(
                {
                    "params": combo,
                    "total_equity": agg["equity"],
                    "winrate": winrate,
                    "trades": agg["trades"],
                    "max_drawdown_pct": agg["max_dd"],
                    "per_symbol": per_sym,
                }
            )
            print(
                f"[{idx}/{len(combos)}] equity={agg['equity']:.2f} winrate={winrate:.1f}% trades={total} dd={agg['max_dd']:.2f}% params={combo}"
            )
        finally:
            restore_params(backup)
    results.sort(key=lambda x: (-x["total_equity"], x["max_drawdown_pct"]))
    return results


def main():
    ap = argparse.ArgumentParser(description="Simple offline backtest using saved OHLCV CSVs.")
    ap.add_argument("--data-glob", default="data/*_5m.csv", help="Glob for CSV files")
    ap.add_argument("--report", default="report.json", help="Where to save summary")
    ap.add_argument("--grid", action="store_true", help="Run simple grid search over key params")
    args = ap.parse_args()

    files = glob.glob(args.data_glob)
    if not files:
        print("No data files found. Run tools/fetch_history.py first.")
        return
    dfs = load_candles(files)

    if args.grid:
        grid = {
            "SPIKE_THRESHOLD_USDT": [config.SPIKE_THRESHOLD_USDT, config.SPIKE_THRESHOLD_USDT * 2],
            "PRICE_JUMP_PERCENT": [config.PRICE_JUMP_PERCENT, max(0.2, config.PRICE_JUMP_PERCENT + 0.3)],
            "ATR_MULTIPLIER": [1.0, 1.2, 1.5],
            "TRAIL_AFTER_PCT": [0.3, 0.5, 0.8],
            "TRAIL_OFFSET_PCT": [0.2, 0.25],
            "BREAKEVEN_AFTER_PCT": [0.3, 0.5, 0.8],
            "PARTIAL_TP_PCT": [0.8, 1.0, 1.2],
            "PARTIAL_TP_SIZE": [0.3, 0.5],
            "RISK_PER_TRADE_PCT": [0.005, 0.01],
            "POSITION_SIZE_PCT": [0.03, 0.05],
            "TIMEOUT_MINUTES": [5, 10, config.TIMEOUT_MINUTES],
        }
        results = grid_search(dfs, grid)
        with open(args.report, "w") as f:
            json.dump(results, f, indent=2)
        top = results[0] if results else {}
        print(f"Saved grid results to {args.report}")
        print(f"Top equity={top.get('total_equity')} winrate={top.get('winrate')} params={top.get('params')}")
    else:
        results = {}
        for sym, df in dfs.items():
            engine = ExecutionEngine(exchange=None, notifier=None, storage=None)
            res = simulate_symbol(engine, sym, df)
            results[sym] = res
            print(
                f"{sym}: balance={res['balance']:.2f}, equity={res['equity']:.2f}, open={res['open_positions']} trades={res['trades']} winrate={res['winrate']:.1f}% dd={res['max_drawdown_pct']:.2f}%"
            )

        with open(args.report, "w") as f:
            json.dump(results, f, indent=2)
        print(f"Saved report to {args.report}")


if __name__ == "__main__":
    main()
