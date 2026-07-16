import unittest

try:
    import config
    from core.risk_manager import RiskManager
except Exception:  # pragma: no cover
    config = None
    RiskManager = None


@unittest.skipIf(RiskManager is None, "app modules not available")
class TestRangePlan(unittest.TestCase):
    def test_buy_sl_respects_min_distance(self):
        # support вплотную к цене; ATR маленький -> должен сработать min_sl_pct
        price = 100.0
        support = 99.95  # 0.05% ниже
        resistance = 101.0
        atr = 0.01  # крошечный ATR
        plan = RiskManager.calculate_range_plan(price, support, resistance, atr, side="buy")
        min_dist = price * config.RANGE_MIN_SL_PCT / 100.0
        self.assertLessEqual(plan["stop_loss"], price - min_dist + 1e-9)
        self.assertEqual(plan["side"], "buy")

    def test_sell_sl_above_entry(self):
        price = 100.0
        support = 99.0
        resistance = 100.05  # 0.05% выше
        atr = 0.01
        plan = RiskManager.calculate_range_plan(price, support, resistance, atr, side="sell")
        min_dist = price * config.RANGE_MIN_SL_PCT / 100.0
        self.assertGreaterEqual(plan["stop_loss"], price + min_dist - 1e-9)
        self.assertEqual(plan["side"], "sell")

    def test_rr_checked_on_tp1(self):
        price = 100.0
        support = 99.0
        resistance = 110.0
        atr = 0.5
        plan = RiskManager.calculate_range_plan(price, support, resistance, atr, side="buy")
        risk = abs(price - plan["stop_loss"])
        reward_tp1 = abs(plan["tp1"] - price)
        self.assertGreaterEqual(reward_tp1 / risk, config.RANGE_MIN_RR - 1e-6)

    def test_stretched_tp1_passes_strategy_rr_check(self):
        # Регресс: когда risk_manager растягивает TP1 ровно до risk*min_rr,
        # пересчёт reward/risk в стратегии может дать 1.4999… из-за float.
        # Стратегия сравнивает с допуском (min_rr - 1e-6), поэтому такой план
        # НЕ должен отклоняться по low_rr. Проверяем инвариант плана + допуск.
        for side, support, resistance in [("buy", 99.0, 110.0), ("sell", 90.0, 101.0)]:
            price = 100.0
            atr = 0.5
            plan = RiskManager.calculate_range_plan(price, support, resistance, atr, side=side)
            risk = abs(price - plan["stop_loss"])
            reward_tp1 = abs(plan["tp1"] - price)
            rr = reward_tp1 / risk
            # именно это условие в range_trading.analyze не должно срабатывать
            self.assertFalse(rr < config.RANGE_MIN_RR - 1e-6, f"{side}: rr={rr} ложно режется")
