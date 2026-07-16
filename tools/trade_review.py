"""
Trade Review - инструмент анализа торговли для докрутки стратегии (agent-facing).

Задача: помогать анализировать, ПОЧЕМУ бот входит редко / теряет прибыльные сетапы,
и куда крутить настройки Range Trading. Работает на тех же данных, что и бот
(та же БД + ccxt-доступ к Bybit), поэтому выводы совпадают с боевым поведением.

Подкоманды:
  reasons              — агрегация причин отклонения сигналов (signals.reason) по стратегии
  trades               — разбор закрытых сделок + диагностика «слишком тесного SL»
  scan SYMBOL [...]    — прогон символа(ов) СЕЙЧАС через детектор диапазона: есть ли range,
                         где цена, вошёл бы бот, и если нет — почему (какой фильтр)
  chart SYMBOL         — печатает корректную Bybit-ссылку (uppercase perp) для открытия в браузере

Примеры:
  python tools/trade_review.py reasons --strategy range
  python tools/trade_review.py trades --limit 20
  python tools/trade_review.py scan VANA/USDT:USDT ETH/USDT:USDT
  python tools/trade_review.py scan --top 20      # топ по 24h-объёму
"""

import argparse
import asyncio
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import ccxt.async_support as ccxt  # noqa: E402
import pandas as pd  # noqa: E402
from colorama import Fore, Style  # noqa: E402

import config  # noqa: E402
from core.risk_manager import RiskManager  # noqa: E402
from strategies.analyzer import ManualTA  # noqa: E402
from strategies.market_regime import MarketRegimeDetector  # noqa: E402


def _db_path() -> str:
    return getattr(config, "DB_FILE", "bot_storage.sqlite")


def _connect() -> sqlite3.Connection:
    path = _db_path()
    if not os.path.exists(path):
        print(f"{Fore.RED}БД не найдена: {path}{Style.RESET_ALL}")
        print(f"{Fore.LIGHTBLACK_EX}Запусти на сервере рядом с ботом или укажи путь через DB_FILE.{Style.RESET_ALL}")
        sys.exit(1)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def make_exchange():
    ex = ccxt.bybit(
        {
            "apiKey": config.BYBIT_API_KEY,
            "secret": config.BYBIT_SECRET,
            "enableRateLimit": True,
            "options": {"defaultType": "swap"},
        }
    )
    if config.TESTNET_MODE:
        ex.set_sandbox_mode(True)
    return ex


def chart_url(symbol: str) -> str:
    """Корректная Bybit-ссылка на perp-график (uppercase, как в execution.build_chart_link)."""
    base = symbol.split("/")[0].replace(".", "")
    return f"https://www.bybit.com/trade/usdt/{base.upper()}USDT"


# ─────────────────────────── reasons ───────────────────────────


def cmd_reasons(args):
    conn = _connect()
    strat = args.strategy
    where = "WHERE decision='rejected'"
    params: list = []
    if strat:
        where += " AND strategy=?"
        params.append(strat)
    rows = conn.execute(
        f"SELECT COALESCE(reason,'(none)') AS r, COUNT(*) AS c FROM signals {where} GROUP BY r ORDER BY c DESC",
        params,
    ).fetchall()
    accepted = conn.execute(
        "SELECT COUNT(*) FROM signals WHERE decision='accepted'" + (" AND strategy=?" if strat else ""),
        ([strat] if strat else []),
    ).fetchone()[0]
    conn.close()

    total_rej = sum(r["c"] for r in rows)
    print(f"\n{Fore.CYAN}📊 Причины отклонения сигналов{' (strategy=' + strat + ')' if strat else ''}{Style.RESET_ALL}")
    print(f"{Fore.LIGHTBLACK_EX}{'─' * 44}{Style.RESET_ALL}")
    if not rows:
        print(f"{Fore.YELLOW}Нет отклонённых сигналов в БД.{Style.RESET_ALL}")
    for r in rows:
        pct = (r["c"] / total_rej * 100) if total_rej else 0
        bar = "█" * int(pct / 3)
        print(f"  {r['r']:<22} {r['c']:>6}  {pct:5.1f}%  {Fore.LIGHTBLACK_EX}{bar}{Style.RESET_ALL}")
    print(f"{Fore.LIGHTBLACK_EX}{'─' * 44}{Style.RESET_ALL}")
    print(f"  Отклонено: {total_rej}   Принято: {accepted}")
    if rows:
        top = rows[0]
        print(
            f"\n{Fore.GREEN}💡 Узкое место: '{top['r']}' — {top['c'] / total_rej * 100:.0f}% отказов. "
            f"Крутить в первую очередь его.{Style.RESET_ALL}"
        )


# ─────────────────────────── trades ───────────────────────────


def cmd_trades(args):
    conn = _connect()
    where = "WHERE ts_close IS NOT NULL"
    params: list = []
    if args.strategy:
        where += " AND plan_mode=?"
        params.append(args.strategy)
    rows = conn.execute(
        f"""SELECT ts_open, ts_close, symbol, side, entry, exit, sl, tp, tp1,
                   pnl_pct, result, duration_sec, plan_mode, exit_reason_detail
            FROM trades {where} ORDER BY ts_open DESC LIMIT ?""",
        params + [args.limit],
    ).fetchall()
    conn.close()

    if not rows:
        print(f"{Fore.YELLOW}Нет закрытых сделок в БД.{Style.RESET_ALL}")
        return

    print(f"\n{Fore.CYAN}💼 Разбор закрытых сделок (последние {len(rows)}){Style.RESET_ALL}")
    print(f"{Fore.LIGHTBLACK_EX}{'─' * 70}{Style.RESET_ALL}")

    tight_sl_cnt = 0
    for r in rows:
        entry = r["entry"] or 0
        sl = r["sl"] or 0
        side = r["side"] or "buy"
        pnl = r["pnl_pct"] or 0.0
        res = r["result"] or ""
        color = Fore.GREEN if pnl >= 0 else Fore.RED

        # Дистанция SL от входа, %
        sl_dist_pct = (abs(entry - sl) / entry * 100) if entry else 0.0
        # Флаг «тесный стоп»: SL был выбит и стоял ближе, чем порог под волатильность.
        # Эвристика: SL-loss при дистанции < текущего RANGE_MIN_SL_PCT — кандидат на «шум выбил».
        tight = "❌" in res and sl_dist_pct > 0 and sl_dist_pct < getattr(config, "RANGE_MIN_SL_PCT", 0.7)
        flag = f"{Fore.YELLOW} ⚠ тесный SL ({sl_dist_pct:.2f}%){Style.RESET_ALL}" if tight else ""
        if tight:
            tight_sl_cnt += 1

        dur = r["duration_sec"] or 0
        print(
            f"  {color}{res:<18}{Style.RESET_ALL} {r['symbol']:<18} {side:<4} "
            f"PnL {color}{pnl:+.2f}%{Style.RESET_ALL}  SL-дист {sl_dist_pct:.2f}%  {dur // 60}м{flag}"
        )

    print(f"{Fore.LIGHTBLACK_EX}{'─' * 70}{Style.RESET_ALL}")
    if tight_sl_cnt:
        print(
            f"{Fore.YELLOW}⚠ {tight_sl_cnt} убыточных сделок с тесным SL — возможно, стоп выбивает шумом. "
            f"Проверь RANGE_MIN_SL_PCT / RANGE_SL_ATR_MULT.{Style.RESET_ALL}"
        )
    else:
        print(f"{Fore.GREEN}✓ Тесных стопов не обнаружено.{Style.RESET_ALL}")


# ─────────────────────────── scan ───────────────────────────


async def _scan_symbol(detector: MarketRegimeDetector, exchange, symbol: str) -> dict:
    """Прогоняет один символ через ту же логику, что Range-стратегия, и возвращает диагноз."""
    out: dict = {"symbol": symbol, "verdict": "", "detail": ""}
    try:
        regime = await detector.detect_regime(symbol, exchange, timeframes=["1h", "4h"])
        trend_regime = regime.get("trend_regime")
        range_info = await detector.has_clear_range(
            symbol,
            exchange,
            lookback=getattr(config, "RANGE_LOOKBACK", 50),
            min_width_pct=getattr(config, "RANGE_MIN_WIDTH_PCT", 0.4),
            trend_regime=trend_regime,
        )
        out["trend"] = trend_regime
        if not range_info.get("has_range"):
            out["verdict"] = "no_range"
            out["detail"] = f"нет чёткого диапазона (trend={trend_regime}, width={range_info.get('width_pct', 0):.2f}%)"
            return out

        support = range_info["support"]
        resistance = range_info["resistance"]
        d_sup = range_info["distance_to_support_pct"]
        d_res = range_info["distance_to_resistance_pct"]
        width = range_info["width_pct"]
        entry_dist = getattr(config, "RANGE_ENTRY_DISTANCE_PCT", 0.4)
        out["range"] = f"[{support:.6g} … {resistance:.6g}] width {width:.2f}%"

        # Направление и близость к границе — точно как в range_trading.analyze
        if d_sup <= entry_dist:
            side = "buy"
            near = f"у поддержки (d={d_sup:.2f}% ≤ {entry_dist}%)"
        elif d_res <= entry_dist:
            side = "sell"
            near = f"у сопротивления (d={d_res:.2f}% ≤ {entry_dist}%)"
        else:
            out["verdict"] = "not_near_boundary"
            out["detail"] = f"цена в середине: d_sup={d_sup:.2f}% d_res={d_res:.2f}% (окно {entry_dist}%)"
            return out

        # ATR для оценки плана
        candles = await exchange.fetch_ohlcv(
            symbol, timeframe=config.TIMEFRAME, limit=getattr(config, "RANGE_LOOKBACK", 50)
        )
        df = pd.DataFrame(candles, columns=["time", "open", "high", "low", "close", "volume"])
        atr = ManualTA.calculate_atr(df).iloc[-1]
        offset = getattr(config, "RANGE_ENTRY_OFFSET_PCT", 0.05) / 100.0
        entry_price = support * (1 + offset) if side == "buy" else resistance * (1 - offset)
        plan = RiskManager.calculate_range_plan(
            price=entry_price, support=support, resistance=resistance, atr=atr, side=side
        )
        risk = abs(entry_price - plan["stop_loss"])
        reward = abs(plan.get("tp1", plan["take_profit"]) - entry_price)
        rr = reward / risk if risk > 0 else 0
        min_rr = getattr(config, "RANGE_MIN_RR", 1.5)
        sl_dist_pct = risk / entry_price * 100

        if rr < min_rr - 1e-6:
            out["verdict"] = "low_rr"
            out["detail"] = f"{side} {near}; R:R={rr:.2f} < {min_rr}; SL-дист {sl_dist_pct:.2f}%"
            return out

        out["verdict"] = "WOULD_ENTER"
        out["detail"] = (
            f"{side} {near}; entry {entry_price:.6g}, SL {plan['stop_loss']:.6g} "
            f"({sl_dist_pct:.2f}%), TP1 {plan.get('tp1'):.6g}, R:R={rr:.2f}"
        )
        return out
    except Exception as e:
        out["verdict"] = "error"
        out["detail"] = str(e)
        return out


async def cmd_scan(args):
    exchange = make_exchange()
    detector = MarketRegimeDetector(exchange)
    try:
        symbols = list(args.symbols)
        if args.top:
            tickers = await exchange.fetch_tickers()
            usdt = [
                (s, t.get("quoteVolume") or 0)
                for s, t in tickers.items()
                if s.endswith("/USDT:USDT") and s not in getattr(config, "IGNORE_LIST", [])
            ]
            usdt.sort(key=lambda x: x[1], reverse=True)
            symbols += [s for s, _ in usdt[: args.top]]

        if not symbols:
            print(f"{Fore.YELLOW}Укажи символы или --top N.{Style.RESET_ALL}")
            return

        print(f"\n{Fore.CYAN}🔎 Скан диапазонов (сейчас), {len(symbols)} символов{Style.RESET_ALL}")
        print(f"{Fore.LIGHTBLACK_EX}{'─' * 70}{Style.RESET_ALL}")

        results = await asyncio.gather(*[_scan_symbol(detector, exchange, s) for s in symbols])

        would_enter = []
        by_verdict: dict = {}
        for r in results:
            v = r["verdict"]
            by_verdict[v] = by_verdict.get(v, 0) + 1
            if v == "WOULD_ENTER":
                would_enter.append(r)
                mark = f"{Fore.GREEN}✅ ВОШЁЛ БЫ{Style.RESET_ALL}"
            elif v == "error":
                mark = f"{Fore.RED}⚠ err{Style.RESET_ALL}"
            else:
                mark = f"{Fore.LIGHTBLACK_EX}— {v}{Style.RESET_ALL}"
            print(f"  {r['symbol']:<20} {mark}  {Fore.LIGHTBLACK_EX}{r['detail']}{Style.RESET_ALL}")

        print(f"{Fore.LIGHTBLACK_EX}{'─' * 70}{Style.RESET_ALL}")
        summary = "  ".join(f"{k}={v}" for k, v in sorted(by_verdict.items(), key=lambda x: -x[1]))
        print(f"  Итог: {summary}")
        if would_enter:
            print(f"\n{Fore.GREEN}Кандидаты на вход прямо сейчас:{Style.RESET_ALL}")
            for r in would_enter:
                print(f"  {r['symbol']}  →  {chart_url(r['symbol'])}")
    finally:
        await exchange.close()


def cmd_chart(args):
    print(chart_url(args.symbol))


def build_parser():
    p = argparse.ArgumentParser(description="Trade Review — анализ торговли для докрутки стратегии")
    sub = p.add_subparsers(dest="cmd", required=True)

    pr = sub.add_parser("reasons", help="агрегация причин отклонения сигналов")
    pr.add_argument("--strategy", default="range", help="фильтр по стратегии (по умолчанию range)")
    pr.set_defaults(func=cmd_reasons)

    pt = sub.add_parser("trades", help="разбор закрытых сделок + диагностика тесного SL")
    pt.add_argument("--limit", type=int, default=20)
    pt.add_argument("--strategy", default=None)
    pt.set_defaults(func=cmd_trades)

    ps = sub.add_parser("scan", help="прогон символов через детектор диапазона сейчас")
    ps.add_argument("symbols", nargs="*", help="символы вида VANA/USDT:USDT")
    ps.add_argument("--top", type=int, default=0, help="добавить топ-N по 24h-объёму")
    ps.set_defaults(func=cmd_scan, is_async=True)

    pc = sub.add_parser("chart", help="корректная Bybit-ссылка на perp-график")
    pc.add_argument("symbol")
    pc.set_defaults(func=cmd_chart)

    return p


def main():
    args = build_parser().parse_args()
    if getattr(args, "is_async", False):
        asyncio.run(args.func(args))
    else:
        args.func(args)


if __name__ == "__main__":
    main()
