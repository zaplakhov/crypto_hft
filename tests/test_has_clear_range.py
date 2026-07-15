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
