import unittest

try:
    import config
    from core.execution import ExecutionEngine
except Exception:
    ExecutionEngine = None


class FakeNotifier:
    def __init__(self):
        self.alerts = []

    async def send_alert(self, message, inline_keyboard=None):
        self.alerts.append(message)


class FakeStorage:
    def __init__(self):
        self.opened = []
        self.closed = []

    def log_trade_open(self, **kwargs):
        self.opened.append(kwargs)

    def log_trade_close(self, **kwargs):
        self.closed.append(kwargs)


class TestMultiPosition(unittest.IsolatedAsyncioTestCase):
    @unittest.skipIf(ExecutionEngine is None, "App modules not available")
    async def test_two_entries_same_symbol_are_independent(self):
        config.PAPER_TRADING = True
        config.MAX_OPEN_POSITIONS = 10
        config.RISK_PER_TRADE_PCT = 0.01
        config.POSITION_SIZE_PCT = 0.5
        config.MAX_TOTAL_RISK_PCT = 1.0
        config.PULLBACK_ENTRY_ENABLED = False
        config.ENTRY_QUALITY_STAKE_REDUCTION = False

        notifier = FakeNotifier()
        storage = FakeStorage()
        engine = ExecutionEngine(exchange=None, notifier=notifier, storage=storage)
        engine.paper_balance = 100.0
        engine.locked_margin = 0.0

        plan = {"stop_loss": 95.0, "take_profit": 120.0, "side": "buy", "plan_mode": "range"}
        ok1 = await engine.execute_trade("XLM/USDT:USDT", dict(plan), 100.0, strategy="range")
        ok2 = await engine.execute_trade("XLM/USDT:USDT", dict(plan), 100.0, strategy="range")

        self.assertTrue(ok1)
        self.assertTrue(ok2)
        # две независимые позиции, обе залогированы на открытие
        self.assertEqual(len(engine.paper_positions), 2)
        self.assertEqual(len(storage.opened), 2)
        # все position_id уникальны и присутствуют в записях
        pids = [p["position_id"] for p in engine.paper_positions.values()]
        self.assertEqual(len(set(pids)), 2)
        self.assertTrue(all(p.get("position_id") for p in storage.opened))
