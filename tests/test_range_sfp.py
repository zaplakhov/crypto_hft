import unittest

try:
    import pandas as pd

    from strategies.range_trading import RangeTradingStrategy
except Exception:  # pragma: no cover
    pd = None
    RangeTradingStrategy = None


@unittest.skipIf(pd is None or RangeTradingStrategy is None, "deps not available")
class TestRangeSFP(unittest.TestCase):
    def _strat(self):
        return RangeTradingStrategy(exchange=None, signal_processor=None)

    def _df(self, highs, lows, closes):
        n = len(highs)
        return pd.DataFrame(
            {
                "time": list(range(n)),
                "open": closes,
                "high": highs,
                "low": lows,
                "close": closes,
                "volume": [1] * n,
            }
        )

    def test_sell_sfp_detects_false_breakout_up(self):
        # свеча пробила resistance=100 вверх (high=101), затем вернулась и закрылась ниже
        support, resistance = 90.0, 100.0
        df = self._df(
            highs=[95, 101, 98, 97],
            lows=[93, 99, 96, 95],
            closes=[94, 99.5, 97, 96],  # текущая (последняя) close < resistance
        )
        self.assertTrue(self._strat()._check_swing_failure(df, support, resistance, "sell", lookback=3))

    def test_sell_no_sfp_in_clean_range(self):
        support, resistance = 90.0, 100.0
        df = self._df(
            highs=[95, 96, 97, 96],
            lows=[93, 94, 95, 94],
            closes=[94, 95, 96, 95],
        )
        self.assertFalse(self._strat()._check_swing_failure(df, support, resistance, "sell", lookback=3))

    def test_buy_sfp_detects_false_breakout_down(self):
        support, resistance = 90.0, 100.0
        df = self._df(
            highs=[95, 92, 94, 95],
            lows=[93, 89, 91, 92],  # вторая свеча пробила support вниз (low=89)
            closes=[94, 90.5, 93, 94],  # текущая close > support
        )
        self.assertTrue(self._strat()._check_swing_failure(df, support, resistance, "buy", lookback=3))
