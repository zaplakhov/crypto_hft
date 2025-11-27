import unittest

try:
    import config
    from core.risk_manager import RiskManager
except Exception:  # pragma: no cover
    RiskManager = None
    config = None


class TestMultiTPAndStructuralPlan(unittest.TestCase):
    @unittest.skipIf(RiskManager is None or config is None, "app modules not available")
    def test_structural_plan_respects_min_rr(self):
        price = 100.0
        structural_levels = {
            "swing_lows": [95.0],
            "swing_highs": [108.0],  # даст RR < 2 при min_rr=2
            "high_volume_levels": [],
            "recent_high": 108.0,
            "recent_low": 95.0,
        }

        orig_min_rr = getattr(config, "MIN_STRUCTURAL_RR", 1.5)
        try:
            config.MIN_STRUCTURAL_RR = 2.0
            plan = RiskManager.calculate_structural_plan(price, structural_levels, min_rr=2.0)
        finally:
            config.MIN_STRUCTURAL_RR = orig_min_rr

        sl = plan["stop_loss"]
        tp = plan["take_profit"]
        risk = price - sl
        reward = tp - price
        rr = reward / risk

        self.assertAlmostEqual(sl, 95.0, places=4)
        self.assertGreaterEqual(rr, 2.0 - 1e-6)

    @unittest.skipIf(RiskManager is None or config is None, "app modules not available")
    def test_structural_plan_falls_back_to_atr_when_levels_invalid(self):
        price = 100.0
        atr = 2.0
        atr_multiplier = 2.5
        structural_levels = {  # не содержит уровней ниже/выше цены
            "swing_lows": [],
            "swing_highs": [],
            "high_volume_levels": [],
            "recent_high": price,  # не выше
            "recent_low": price,   # не ниже
        }

        plan = RiskManager.calculate_structural_plan(
            price, structural_levels, min_rr=1.5, atr=atr, atr_multiplier=atr_multiplier
        )

        expected_sl = price - atr * atr_multiplier
        expected_tp = price + atr * atr_multiplier * 1.5
        self.assertAlmostEqual(plan["stop_loss"], expected_sl)
        self.assertAlmostEqual(plan["take_profit"], expected_tp)
        self.assertEqual(plan["plan_mode"], "atr")

    @unittest.skipIf(RiskManager is None or config is None, "app modules not available")
    def test_multi_tp_plan_basic(self):
        price = 100.0
        atr = 2.0

        orig_vals = {
            "TP1_ATR_MULTIPLIER": getattr(config, "TP1_ATR_MULTIPLIER", 1.5),
            "TP2_ATR_MULTIPLIER": getattr(config, "TP2_ATR_MULTIPLIER", 2.5),
            "TP1_SIZE": getattr(config, "TP1_SIZE", 0.5),
            "TP2_SIZE": getattr(config, "TP2_SIZE", 0.5),
            "SL_AFTER_TP1_PCT": getattr(config, "SL_AFTER_TP1_PCT", 0.3),
        }
        try:
            config.TP1_ATR_MULTIPLIER = 1.5
            config.TP2_ATR_MULTIPLIER = 2.5
            config.TP1_SIZE = 0.4
            config.TP2_SIZE = 0.6
            config.SL_AFTER_TP1_PCT = 0.3

            plan = RiskManager.calculate_multi_tp_plan(price, atr)
        finally:
            for k, v in orig_vals.items():
                setattr(config, k, v)

        self.assertAlmostEqual(plan["tp1"], price + atr * 1.5)
        self.assertAlmostEqual(plan["tp2"], price + atr * 2.5)
        self.assertAlmostEqual(plan["tp1_size"], 0.4)
        self.assertAlmostEqual(plan["tp2_size"], 0.6)
        self.assertAlmostEqual(plan["sl_after_tp1"], price * (1 + 0.3 / 100.0))


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
