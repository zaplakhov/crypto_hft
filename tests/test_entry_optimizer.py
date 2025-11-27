import unittest

try:
    import config
    from strategies.entry_optimizer import EntryOptimizer
except Exception:  # pragma: no cover
    EntryOptimizer = None
    config = None


class TestEntryOptimizer(unittest.TestCase):
    @unittest.skipIf(EntryOptimizer is None or config is None, "app modules not available")
    def test_entry_quality_ideal_is_one(self):
        opt = EntryOptimizer(exchange=None)
        config.PULLBACK_MAX_DISTANCE_PCT = 0.5
        q = opt.calculate_entry_quality(ideal_price=100.0, actual_price=100.0)
        self.assertAlmostEqual(q, 1.0, places=6)

    @unittest.skipIf(EntryOptimizer is None or config is None, "app modules not available")
    def test_entry_quality_zero_when_out_of_range(self):
        opt = EntryOptimizer(exchange=None)
        config.PULLBACK_MAX_DISTANCE_PCT = 0.5
        # Отклонение ровно на max_distance_pct -> качество 0
        actual = 100.0 * (1 + config.PULLBACK_MAX_DISTANCE_PCT / 100.0)
        q = opt.calculate_entry_quality(ideal_price=100.0, actual_price=actual)
        self.assertAlmostEqual(q, 0.0, places=6)

    @unittest.skipIf(EntryOptimizer is None or config is None, "app modules not available")
    def test_entry_quality_monotonic(self):
        opt = EntryOptimizer(exchange=None)
        config.PULLBACK_MAX_DISTANCE_PCT = 1.0
        q1 = opt.calculate_entry_quality(ideal_price=100.0, actual_price=100.2)  # ближе
        q2 = opt.calculate_entry_quality(ideal_price=100.0, actual_price=101.0)  # дальше
        self.assertGreater(q1, q2)

    @unittest.skipIf(EntryOptimizer is None or config is None, "app modules not available")
    def test_entry_quality_when_no_ideal_price(self):
        opt = EntryOptimizer(exchange=None)
        q = opt.calculate_entry_quality(ideal_price=0.0, actual_price=100.0)
        # В этом случае возвращается среднее качество 0.5
        self.assertAlmostEqual(q, 0.5, places=6)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
