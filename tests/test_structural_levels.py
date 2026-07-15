import unittest

try:
    import pandas as pd

    from strategies.structural_levels import StructuralLevelsDetector
except Exception:  # pragma: no cover
    pd = None
    StructuralLevelsDetector = None


class TestStructuralLevels(unittest.TestCase):
    @unittest.skipIf(pd is None or StructuralLevelsDetector is None, "pandas or app modules not available")
    def test_detect_swing_levels_simple_pattern(self):
        """Простой паттерн с одним явным swing high и swing low.

        Оба экстремума размещены не на краях серии (индексы 2 и 6 из 11),
        так как detect_swing_levels структурно не может распознать swing
        point без полного окна в swing_period свечей по обе стороны.
        """
        data = {
            "time": list(range(11)),
            "open": [13, 12, 11, 12, 13, 14, 13, 12, 11, 12, 13],
            "high": [13, 12, 11, 12, 13, 15, 13, 12, 11, 12, 13],
            "low": [13, 12, 9, 12, 13, 12, 13, 12, 9, 12, 13],
            "close": [13, 12, 11, 12, 13, 14, 13, 12, 11, 12, 13],
            "volume": [1] * 11,
        }
        df = pd.DataFrame(data)

        levels = StructuralLevelsDetector.detect_swing_levels(df, lookback=11, swing_period=2)
        swing_highs = levels["swing_highs"]
        swing_lows = levels["swing_lows"]

        # Ожидаем хотя бы один swing high около 15 и один swing low около 9
        self.assertTrue(any(abs(h - 15) < 1e-6 for h in swing_highs))
        self.assertTrue(any(abs(l - 9) < 1e-6 for l in swing_lows))

    @unittest.skipIf(pd is None or StructuralLevelsDetector is None, "pandas or app modules not available")
    def test_get_recent_extremes_uses_lookback(self):
        data = {
            "time": list(range(6)),
            "open": [10, 11, 12, 13, 14, 15],
            "high": [10, 12, 13, 15, 16, 20],
            "low": [9, 10, 11, 12, 13, 14],
            "close": [10, 11, 12, 14, 15, 19],
            "volume": [1, 2, 3, 4, 5, 6],
        }
        df = pd.DataFrame(data)

        extremes = StructuralLevelsDetector.get_recent_extremes(df, lookback=3)
        # Последние 3 свечи: high = [15, 16, 20], low = [12, 13, 14]
        self.assertAlmostEqual(extremes["recent_high"], 20)
        self.assertAlmostEqual(extremes["recent_low"], 12)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
