import asyncio
import unittest

try:
    import config
    from core.execution import ExecutionEngine
except Exception:  # pragma: no cover
    config = None
    ExecutionEngine = None


class FakeNotifier:
    async def send_alert(self, *a, **k):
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
        pos = eng.paper_positions["X/USDT:USDT"]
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
