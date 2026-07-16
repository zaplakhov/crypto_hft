import asyncio
import unittest

try:
    import pandas as pd

    from strategies.market_regime import MarketRegimeDetector
except Exception:  # pragma: no cover
    pd = None
    MarketRegimeDetector = None


class FakeExchange:
    def __init__(self, candles):
        self._candles = candles

    async def fetch_ohlcv(self, symbol, timeframe=None, limit=None):
        return self._candles


def _trending_candles(n=60):
    # монотонный рост -> нет swing_low ниже последней цены
    return [[i, 100 + i, 100 + i + 0.5, 100 + i - 0.5, 100 + i, 10] for i in range(n)]


def _range_candles(n=60):
    # пила между 100 и 104
    out = []
    for i in range(n):
        base = 100 if i % 6 < 3 else 104
        out.append([i, base, base + 0.5, base - 0.5, base, 10])
    return out


def _clear_flat_range_candles(n=60):
    """
    Флэт с явным swing_low и swing_high по обе стороны от текущей (последней) цены,
    которая остаётся в середине диапазона (не на границе).
    """
    base = 102.0
    out = [[i, base, base + 0.3, base - 0.3, base, 10] for i in range(n)]

    low_idx = 20
    high_idx = 40
    for offset in range(-3, 4):
        depth = 3 - abs(offset)
        val = base - depth * 0.7
        out[low_idx + offset] = [low_idx + offset, val, val + 0.3, val - 0.3, val, 10]
    out[low_idx] = [low_idx, base - 3.0, base - 2.7, base - 3.2, base - 3.0, 10]

    for offset in range(-3, 4):
        depth = 3 - abs(offset)
        val = base + depth * 0.7
        out[high_idx + offset] = [high_idx + offset, val, val + 0.3, val - 0.3, val, 10]
    out[high_idx] = [high_idx, base + 3.0, base + 3.2, base + 2.7, base + 3.0, 10]

    return out


@unittest.skipIf(pd is None or MarketRegimeDetector is None, "deps not available")
class TestHasClearRange(unittest.TestCase):
    def test_trending_no_range(self):
        det = MarketRegimeDetector(exchange=None)
        ex = FakeExchange(_trending_candles())
        res = asyncio.run(det.has_clear_range("X/USDT:USDT", ex, trend_regime="TRENDING_UP"))
        self.assertFalse(res["has_range"])

    def test_not_flat_rejected(self):
        det = MarketRegimeDetector(exchange=None)
        ex = FakeExchange(_range_candles())
        res = asyncio.run(det.has_clear_range("X/USDT:USDT", ex, trend_regime="TRENDING_UP"))
        self.assertFalse(res["has_range"])

    def test_clear_flat_range_detected(self):
        # Позитивный кейс: реальные swing_low/swing_high по обе стороны цены + FLAT-режим
        # должны дать has_range=True с корректными support/resistance.
        det = MarketRegimeDetector(exchange=None)
        ex = FakeExchange(_clear_flat_range_candles())
        res = asyncio.run(det.has_clear_range("X/USDT:USDT", ex, trend_regime="FLAT"))
        self.assertTrue(res["has_range"])
        self.assertLess(res["support"], res["current_price"])
        self.assertLess(res["current_price"], res["resistance"])
