import asyncio
import time
import unittest

try:
    import config
    from main import ExecutionEngine
except Exception:
    ExecutionEngine = None


class FakeNotifier:
    async def send_alert(self, message):
        return None


class FakeStorage:
    def __init__(self):
        self.closed = []

    def log_trade_close(self, **kwargs):
        self.closed.append(kwargs)

    def log_trade_open(self, **kwargs):
        return None


class TestExecutionEngine(unittest.IsolatedAsyncioTestCase):
    @unittest.skipIf(ExecutionEngine is None, "App modules not available")
    async def test_trailing_updates_sl(self):
        notifier = FakeNotifier()
        storage = FakeStorage()
        engine = ExecutionEngine(exchange=None, notifier=notifier, storage=storage)

        # настроим трейлинг
        config.TRAIL_AFTER_PCT = 0.5
        config.TRAIL_OFFSET_PCT = 0.25
        config.TIMEOUT_MINUTES = 0

        engine.paper_positions["TEST/USDT:USDT"] = {
            "entry": 100.0,
            "tp": 1000.0,
            "sl": 95.0,
            "start_time": time.time(),
            "symbol": "TEST/USDT:USDT",
            "peak": 100.0,
        }
        tickers = {"TEST/USDT:USDT": {"last": 105.0}}

        await engine.monitor_paper_positions(tickers)
        new_sl = engine.paper_positions["TEST/USDT:USDT"]["sl"]
        self.assertGreater(new_sl, 95.0)  # трейлинг подтянул SL

    @unittest.skipIf(ExecutionEngine is None, "App modules not available")
    async def test_timeout_closes_position(self):
        notifier = FakeNotifier()
        storage = FakeStorage()
        engine = ExecutionEngine(exchange=None, notifier=notifier, storage=storage)

        config.TRAIL_AFTER_PCT = 0
        config.TIMEOUT_MINUTES = 0.0001  # очень короткий TTL

        engine.paper_positions["TEST/USDT:USDT"] = {
            "entry": 100.0,
            "tp": 200.0,
            "sl": 90.0,
            "start_time": time.time() - 10,  # давно открыто
            "symbol": "TEST/USDT:USDT",
            "peak": 100.0,
        }
        tickers = {"TEST/USDT:USDT": {"last": 99.0}}

        await engine.monitor_paper_positions(tickers)

        # позиция должна быть закрыта по тайм-ауту
        self.assertFalse(engine.paper_positions)
        self.assertTrue(any(c["reason"] == "timeout" for c in storage.closed))


if __name__ == "__main__":
    asyncio.run(unittest.main())
