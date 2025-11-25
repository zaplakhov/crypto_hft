import unittest
try:
    import pandas as pd
    import numpy as np
    from main import ManualTA
except Exception:  # pragma: no cover
    pd = None
    ManualTA = None


class TestTA(unittest.TestCase):
    @unittest.skipIf(pd is None or ManualTA is None, "pandas or app modules not available")
    def test_rsi_trending_up(self):
        # монотонный рост -> RSI близко к 100
        series = pd.Series(np.linspace(1, 100, 100))
        rsi = ManualTA.calculate_rsi(series).iloc[-1]
        self.assertGreater(rsi, 90)

    @unittest.skipIf(pd is None or ManualTA is None, "pandas or app modules not available")
    def test_rsi_flat(self):
        # плоская серия -> RSI около 50
        series = pd.Series([1] * 50)
        rsi = ManualTA.calculate_rsi(series).iloc[-1]
        self.assertAlmostEqual(rsi, 50, delta=1e-6)

    @unittest.skipIf(pd is None or ManualTA is None, "pandas or app modules not available")
    def test_atr_zero_for_flat_market(self):
        df = pd.DataFrame({
            "high": [10] * 20,
            "low": [10] * 20,
            "close": [10] * 20,
        })
        atr = ManualTA.calculate_atr(df).iloc[-1]
        self.assertEqual(atr, 0)


if __name__ == "__main__":
    unittest.main()
