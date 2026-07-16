#!/usr/bin/env python3
"""Пересчёт исторического PnL для сделок с частичной фиксацией (tp1_taken=1).

Фон: раньше _finalize_position считал pnl_pct только по остатку позиции,
теряя прибыль, зафиксированную на TP1. Из-за этого сделки «TP1 в плюс + остаток
в безубыток» писались как LOSS. Код исправлен (полный PnL = realized TP1 + остаток),
но старые строки в БД остались с неверными pnl_pct и метками result.

Что делает скрипт (только tp1_taken=1, tp2_taken=0 — детерминированный случай):
  full_pnl% = tp1_size · leg(entry→tp1) + (1-tp1_size) · leg(entry→exit) − комиссии
где leg — направленная доходность (buy: (px-entry)/entry; sell: (entry-px)/entry),
с учётом slippage и комиссий обеих ног, как в core/execution.

result переводится в ✅/❌ по знаку полного PnL (winrate в /stats считается по эмодзи).

По умолчанию dry-run. Флаг --apply записывает изменения в БД.
"""

import argparse
import os
import sys

import psycopg
from dotenv import load_dotenv

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config  # noqa: E402

TP1_SIZE = config.RANGE_TP1_SIZE  # 0.5 — детерминированная доля range-TP1
FEE = config.TRADING_FEE_RATE
SLIP = config.SLIPPAGE_PCT / 100


def leg_return(side, entry, px, is_exit):
    """Направленная доходность одной ноги с учётом слиппеджа на выходе."""
    # на выходе шорт закрывается покупкой (хуже вверх), лонг продажей (хуже вниз)
    if side == "sell":
        fill = px * (1 + SLIP) if is_exit else px
        return (entry - fill) / entry
    fill = px * (1 - SLIP) if is_exit else px
    return (fill - entry) / entry


def full_pnl_pct(side, entry, tp1, exit_px):
    """Полный PnL% по всей сделке: нога TP1 + нога остатка, минус комиссии.

    Комиссии: на каждую ногу — открытие (по её доле) + закрытие. Приближаем
    как fee на вход+выход от доли объёма (в долях цены), совпадает с моделью кода
    в пределах округления, т.к. stake пропорционален доле.
    """
    # на TP1 в коде _realize_partial применяет слиппедж выхода (tp1 достигается по рынку)
    r_tp1 = leg_return(side, entry, tp1, is_exit=True)
    r_rest = leg_return(side, entry, exit_px, is_exit=True)
    gross = TP1_SIZE * r_tp1 + (1 - TP1_SIZE) * r_rest
    # комиссии: открытие всей позиции (1.0) + закрытие двух ног (по доле) ≈ вход + выход
    fee = FEE * 1.0 + FEE * 1.0  # fee_open (весь объём) + fee_close (весь объём) в долях цены
    return (gross - fee) * 100


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="записать изменения в БД (иначе dry-run)")
    args = ap.parse_args()

    load_dotenv()
    dsn = (
        f"host={os.getenv('PG_HOST')} port={os.getenv('PG_PORT')} "
        f"dbname={os.getenv('PG_DATABASE')} user={os.getenv('PG_USER')} "
        f"password={os.getenv('PG_PASSWORD')}"
    )

    with psycopg.connect(dsn) as conn:
        cur = conn.execute(
            """SELECT id, symbol, side, entry, exit, tp1, result, pnl_pct
               FROM trades
               WHERE ts_close IS NOT NULL AND tp1_taken=1 AND tp2_taken=0
                 AND tp1 IS NOT NULL AND exit IS NOT NULL AND entry IS NOT NULL
                 AND side IS NOT NULL
               ORDER BY id"""
        )
        rows = cur.fetchall()

        print(f"Кандидатов на пересчёт (tp1_taken=1, tp2_taken=0): {len(rows)}\n")
        print(f"{'id':>4} {'symbol':<14} {'side':<4} {'old_pnl':>8} {'new_pnl':>8}  {'old→new result'}")
        print("-" * 80)

        updates = []
        for r in rows:
            tid, symbol, side, entry, exit_px, tp1, result, old_pnl = r
            new_pnl = full_pnl_pct(side, float(entry), float(tp1), float(exit_px))
            if new_pnl > 0:
                new_result = "✅ WIN (SL trail)"
            else:
                new_result = "❌ LOSS (SL)"
            # сохраняем «⚠️ CLOSED MANUAL» и timeout как есть — они не про win/loss
            if "MANUAL" in (result or "") or "TIMEOUT" in (result or ""):
                new_result = result
            changed = abs(float(old_pnl) - new_pnl) > 1e-6 or new_result != result
            flag = "  <-- изменится" if changed else ""
            sym = symbol.split("/")[0]
            print(f"{tid:>4} {sym:<14} {side:<4} {float(old_pnl):>8.3f} {new_pnl:>8.3f}  {result} → {new_result}{flag}")
            if changed:
                updates.append((tid, new_pnl, new_result))

        print("-" * 80)
        print(f"Будет обновлено строк: {len(updates)}")

        if not args.apply:
            print("\nDRY-RUN. Ничего не записано. Для применения добавьте --apply")
            return

        for tid, new_pnl, new_result in updates:
            conn.execute(
                "UPDATE trades SET pnl_pct=%s, result=%s WHERE id=%s",
                (new_pnl, new_result, tid),
            )
        conn.commit()
        print(f"\n✅ Применено: обновлено {len(updates)} строк.")


if __name__ == "__main__":
    main()
