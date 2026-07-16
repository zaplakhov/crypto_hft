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

    def test_tp1_always_inside_range_buy(self):
        # Ключевой инвариант: TP1 (частичная фиксация) должен быть достижим
        # ВНУТРИ диапазона, а не растянут за границу. Раньше при входе близко
        # к mid_range TP1 растягивался под min_RR и улетал выше resistance —
        # частичная фиксация не срабатывала ни разу.
        price = 100.0
        support = 99.0
        resistance = 110.0
        atr = 0.5
        plan = RiskManager.calculate_range_plan(price, support, resistance, atr, side="buy")
        # TP1 в сторону профита и не дальше границы
        self.assertGreater(plan["tp1"], price)
        self.assertLessEqual(plan["tp1"], resistance + 1e-9)
        # TP1 не дальше основного TP (границы)
        self.assertLessEqual(plan["tp1"], plan["take_profit"] + 1e-9)

    def test_tp1_always_inside_range_sell(self):
        price = 100.0
        support = 90.0
        resistance = 101.0
        atr = 0.5
        plan = RiskManager.calculate_range_plan(price, support, resistance, atr, side="sell")
        self.assertLess(plan["tp1"], price)
        self.assertGreaterEqual(plan["tp1"], support - 1e-9)
        self.assertGreaterEqual(plan["tp1"], plan["take_profit"] - 1e-9)

    def test_tp1_near_mid_when_entry_far_from_boundary(self):
        # Вход у самой границы: TP1 должен быть около mid_range (частичная
        # фиксация на середине), а не у противоположной границы.
        price = 99.2  # у поддержки 99.0
        support = 99.0
        resistance = 110.0
        atr = 0.2
        plan = RiskManager.calculate_range_plan(price, support, resistance, atr, side="buy")
        mid = (support + resistance) / 2
        self.assertAlmostEqual(plan["tp1"], mid, delta=0.05)

    def test_tp1_not_behind_entry_when_entry_past_mid(self):
        # Вход УЖЕ за серединой (близко к границе-цели): TP1=mid оказался бы
        # "позади" цены. Тогда TP1 должен сместиться в сторону профита,
        # а не остаться на mid и не сработать сразу.
        price = 108.0  # выше mid=104.5, близко к resistance=110
        support = 99.0
        resistance = 110.0
        atr = 0.3
        plan = RiskManager.calculate_range_plan(price, support, resistance, atr, side="buy")
        self.assertGreater(plan["tp1"], price)
        self.assertLessEqual(plan["tp1"], resistance + 1e-9)
