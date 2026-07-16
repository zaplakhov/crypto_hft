import asyncio
import re
import unittest
from unittest.mock import AsyncMock

try:
    import config
    from core.execution import ExecutionEngine
except Exception:  # pragma: no cover
    config = None
    ExecutionEngine = None


class FakeEntryOptimizer:
    """Мок оптимизатора входа: должен НЕ вызываться для range-планов."""

    def __init__(self):
        self.wait_for_pullback_entry = AsyncMock(return_value=999.0)

    def calculate_entry_quality(self, ideal_price, entry_price):
        return 1.0


class FakeNotifier:
    def __init__(self):
        self.messages = []

    async def send_alert(self, msg, *a, **k):
        self.messages.append(msg)
        return None


class FakeStorage:
    def log_trade_open(self, **k):
        pass

    def log_trade_close(self, **k):
        pass


@unittest.skipIf(ExecutionEngine is None, "deps not available")
class TestExecutionSide(unittest.TestCase):
    def _engine(self):
        eng = ExecutionEngine(exchange=None, notifier=FakeNotifier(), storage=FakeStorage())
        eng.entry_optimizer = None  # отключаем pullback в тесте
        return eng

    def test_sell_position_opens(self):
        eng = self._engine()
        plan = {
            "side": "sell",
            "stop_loss": 101.0,
            "take_profit": 95.0,
            "risk_pct": 1.0,
            "plan_mode": "range",
        }
        ok = asyncio.run(eng.execute_trade("X/USDT:USDT", plan, current_price=100.0, strategy="range"))
        self.assertTrue(ok)
        pos = next(iter(eng.paper_positions.values()))
        self.assertEqual(pos["side"], "sell")
        self.assertGreater(pos["risk_amount"], 0)

    def test_sell_sl_hit_detection(self):
        eng = self._engine()
        pos = {"side": "sell", "sl": 101.0, "entry": 100.0}
        self.assertTrue(eng._is_sl_hit(pos, 101.5))
        self.assertFalse(eng._is_sl_hit(pos, 100.5))

    def test_sell_tp_hit_detection(self):
        eng = self._engine()
        pos = {"side": "sell"}
        self.assertTrue(eng._is_tp_hit(pos, 94.0, 95.0))
        self.assertFalse(eng._is_tp_hit(pos, 96.0, 95.0))

    def test_sell_entry_slippage_is_directional_downward(self):
        # Шорт: слиппедж на входе должен ухудшать цену продажи, т.е. цена ниже entry_price
        eng = self._engine()
        entry_price = 100.0
        plan = {
            "side": "sell",
            "stop_loss": 101.0,
            "take_profit": 95.0,
            "risk_pct": 1.0,
            "plan_mode": "range",
        }
        ok = asyncio.run(eng.execute_trade("X/USDT:USDT", plan, current_price=entry_price, strategy="range"))
        self.assertTrue(ok)
        pos = next(iter(eng.paper_positions.values()))
        self.assertLess(pos["fill_entry"], entry_price)

    def test_buy_entry_slippage_is_directional_upward(self):
        # Лонг: слиппедж на входе должен ухудшать цену покупки, т.е. цена выше entry_price
        eng = self._engine()
        entry_price = 100.0
        plan = {
            "side": "buy",
            "stop_loss": 99.0,
            "take_profit": 105.0,
            "risk_pct": 1.0,
            "plan_mode": "range",
        }
        ok = asyncio.run(eng.execute_trade("Y/USDT:USDT", plan, current_price=entry_price, strategy="range"))
        self.assertTrue(ok)
        pos = next(iter(eng.paper_positions.values()))
        self.assertGreater(pos["fill_entry"], entry_price)

    def test_range_plan_bypasses_pullback_optimizer(self):
        # Для range-плана вход должен остаться у границы диапазона (entry_price),
        # оптимизатор отката (pullback) не должен переопределять цену входа.
        eng = self._engine()
        fake_optimizer = FakeEntryOptimizer()
        eng.entry_optimizer = fake_optimizer
        entry_price = 100.0
        plan = {
            "side": "sell",
            "stop_loss": 101.0,
            "take_profit": 95.0,
            "risk_pct": 1.0,
            "plan_mode": "range",
        }
        ok = asyncio.run(eng.execute_trade("Z/USDT:USDT", plan, current_price=entry_price, strategy="range"))
        self.assertTrue(ok)
        # Оптимизатор отката не должен вызываться для range-плана
        fake_optimizer.wait_for_pullback_entry.assert_not_awaited()
        pos = next(iter(eng.paper_positions.values()))
        # fill_entry должен быть рассчитан от исходного entry_price (граница диапазона),
        # а не от "оптимизированной" цены 999.0, которую вернул бы pullback-оптимизатор
        self.assertLess(pos["fill_entry"], entry_price)
        self.assertAlmostEqual(pos["fill_entry"], entry_price * (1 - config.SLIPPAGE_PCT / 100), places=6)

    def test_sell_open_alert_has_positive_reward(self):
        # Для валидного sell-плана (TP ниже entry) награда в алерте о входе
        # должна быть положительной, а не отрицательной.
        eng = self._engine()
        plan = {
            "side": "sell",
            "stop_loss": 101.0,
            "take_profit": 95.0,
            "risk_pct": 1.0,
            "plan_mode": "range",
        }
        ok = asyncio.run(eng.execute_trade("W/USDT:USDT", plan, current_price=100.0, strategy="range"))
        self.assertTrue(ok)
        self.assertEqual(len(eng.notifier.messages), 1)
        msg = eng.notifier.messages[0]
        match = re.search(r"Награда:.*?(-?\d+\.\d+)%", msg)
        self.assertIsNotNone(match)
        reward_pct = float(match.group(1))
        self.assertGreater(reward_pct, 0)
