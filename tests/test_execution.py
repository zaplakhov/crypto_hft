import asyncio
import time
import unittest

try:
    import config
    from core.execution import ExecutionEngine
except Exception:
    ExecutionEngine = None


class FakeNotifier:
    async def send_alert(self, message, inline_keyboard=None):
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

    @unittest.skipIf(ExecutionEngine is None, "App modules not available")
    async def test_risk_based_stake_respects_caps(self):
        notifier = FakeNotifier()
        storage = FakeStorage()

        # сохранить настройки
        orig_vals = {
            "POSITION_SIZE_PCT": config.POSITION_SIZE_PCT,
            "RISK_PER_TRADE_PCT": config.RISK_PER_TRADE_PCT,
            "MAX_TOTAL_RISK_PCT": config.MAX_TOTAL_RISK_PCT,
            "PAPER_START_BALANCE": config.PAPER_START_BALANCE,
            "SLIPPAGE_PCT": config.SLIPPAGE_PCT,
        }
        try:
            config.POSITION_SIZE_PCT = 0.10  # 10% cap
            config.RISK_PER_TRADE_PCT = 0.02  # 2% риска
            config.MAX_TOTAL_RISK_PCT = 0.10
            config.PAPER_START_BALANCE = 100.0
            config.SLIPPAGE_PCT = 0.0

            engine = ExecutionEngine(exchange=None, notifier=notifier, storage=storage)
            plan = {"stop_loss": 90.0, "take_profit": 120.0}
            success = await engine.execute_trade("T/USDT:USDT", plan, current_price=100.0)
            self.assertTrue(success)

            pos = next(iter(engine.paper_positions.values()))
            # stake capped by position size: 10% * equity = $10 (risk-based stake would be 20)
            self.assertAlmostEqual(pos["stake"], 10.0, places=2)
            self.assertAlmostEqual(engine.paper_balance, 90.0, places=2)
            self.assertAlmostEqual(engine.locked_margin, 10.0, places=2)
            # risk recorded (~$1 with 10% stop distance)
            self.assertAlmostEqual(pos["risk_amount"], 1.0, places=2)
        finally:
            for k, v in orig_vals.items():
                setattr(config, k, v)

    @unittest.skipIf(ExecutionEngine is None, "App modules not available")
    async def test_final_pnl_includes_realized_tp1(self):
        """PnL закрытия учитывает прибыль, зафиксированную на TP1.

        Регресс: раньше _finalize_position считал pnl только по остатку,
        поэтому «TP1 взят + остаток в безубыток» писался как LOSS.
        """
        notifier = FakeNotifier()
        storage = FakeStorage()

        orig_vals = {
            "SLIPPAGE_PCT": config.SLIPPAGE_PCT,
            "TRAIL_AFTER_PCT": config.TRAIL_AFTER_PCT,
            "BREAKEVEN_AFTER_PCT": config.BREAKEVEN_AFTER_PCT,
            "TRADING_FEE_RATE": getattr(config, "TRADING_FEE_RATE", 0.0),
        }
        try:
            config.SLIPPAGE_PCT = 0.0
            config.TRAIL_AFTER_PCT = 0.0
            config.BREAKEVEN_AFTER_PCT = 0.0
            config.TRADING_FEE_RATE = 0.0  # без комиссий, чтобы проверить чистую арифметику
            engine = ExecutionEngine(exchange=None, notifier=notifier, storage=storage)

            engine.paper_balance = 80.0
            engine.locked_margin = 20.0
            # buy: entry 100, TP1 110 (забираем 50%), остаток выходит по SL в безубыток (100)
            engine.paper_positions["P/USDT:USDT"] = {
                "entry": 100.0,
                "side": "buy",
                "tp": 200.0,  # далеко, не мешает
                "tp1": 110.0,
                "tp1_size": 0.5,
                "sl": 90.0,
                "sl_after_tp1": 100.0,  # безубыток остатка
                "start_time": time.time(),
                "symbol": "P/USDT:USDT",
                "peak": 100.0,
                "stake": 20.0,
                "initial_stake": 20.0,
                "risk_amount": 2.0,
                "fill_entry": 100.0,
                "qty": 0.2,
                "tp1_taken": False,
                "plan_mode": "range",
                "strategy": "range",
            }

            # 1) цена достигает TP1 → фиксируем половину в плюс, SL остатка -> 100
            await engine.monitor_paper_positions({"P/USDT:USDT": {"last": 110.0}})
            self.assertTrue(engine.paper_positions["P/USDT:USDT"]["tp1_taken"])

            # 2) цена откатывается ровно на безубыток остатка → закрытие остатка по SL
            await engine.monitor_paper_positions({"P/USDT:USDT": {"last": 100.0}})
            self.assertFalse(engine.paper_positions)

            self.assertTrue(storage.closed, "сделка должна быть закрыта")
            close = storage.closed[-1]
            # TP1: +10% на половине объёма ($1), остаток: 0 → полный PnL положительный
            self.assertGreater(
                close["pnl_pct"],
                0.0,
                f"полный PnL должен учитывать прибыль TP1, получено {close['pnl_pct']}",
            )
            # плюсовой выход по SL классифицируется как WIN (иначе winrate врёт)
            self.assertIn("✅", close["result"])
        finally:
            for k, v in orig_vals.items():
                setattr(config, k, v)

    @unittest.skipIf(ExecutionEngine is None, "App modules not available")
    async def test_tp1_remainder_trails_instead_of_hard_breakeven(self):
        """После TP1 остаток в range ведёт трейлинг за ценой, а не стоит в безубытке."""
        notifier = FakeNotifier()
        storage = FakeStorage()

        orig_vals = {
            "SLIPPAGE_PCT": config.SLIPPAGE_PCT,
            "TRAIL_AFTER_PCT": config.TRAIL_AFTER_PCT,
            "BREAKEVEN_AFTER_PCT": config.BREAKEVEN_AFTER_PCT,
            "RANGE_TP1_TRAIL_AFTER_PCT": getattr(config, "RANGE_TP1_TRAIL_AFTER_PCT", 0.3),
            "RANGE_TP1_TRAIL_OFFSET_PCT": getattr(config, "RANGE_TP1_TRAIL_OFFSET_PCT", 0.15),
        }
        try:
            config.SLIPPAGE_PCT = 0.0
            config.TRAIL_AFTER_PCT = 0.0  # старый общий трейлинг выключен
            config.BREAKEVEN_AFTER_PCT = 0.0
            config.RANGE_TP1_TRAIL_AFTER_PCT = 0.3
            config.RANGE_TP1_TRAIL_OFFSET_PCT = 0.15
            engine = ExecutionEngine(exchange=None, notifier=notifier, storage=storage)

            engine.paper_balance = 80.0
            engine.locked_margin = 20.0
            engine.paper_positions["P/USDT:USDT"] = {
                "entry": 100.0,
                "side": "buy",
                "tp": 200.0,
                "tp1": 110.0,
                "tp1_size": 0.5,
                "sl": 90.0,
                "sl_after_tp1": 100.0,
                "start_time": time.time(),
                "symbol": "P/USDT:USDT",
                "peak": 100.0,
                "stake": 20.0,
                "initial_stake": 20.0,
                "risk_amount": 2.0,
                "fill_entry": 100.0,
                "qty": 0.2,
                "tp1_taken": False,
                "plan_mode": "range",
                "strategy": "range",
            }

            # TP1 сработал → SL остатка стартует у безубытка/плюса
            await engine.monitor_paper_positions({"P/USDT:USDT": {"last": 110.0}})
            sl_after_tp1 = engine.paper_positions["P/USDT:USDT"]["sl"]

            # Цена идёт дальше в прибыль → трейлинг обязан подтянуть SL выше стартового
            await engine.monitor_paper_positions({"P/USDT:USDT": {"last": 115.0}})
            trailed_sl = engine.paper_positions["P/USDT:USDT"]["sl"]
            self.assertGreater(
                trailed_sl,
                sl_after_tp1,
                "SL остатка должен следовать за ценой после TP1",
            )
        finally:
            for k, v in orig_vals.items():
                setattr(config, k, v)

    @unittest.skipIf(ExecutionEngine is None, "App modules not available")
    async def test_partial_take_and_breakeven(self):
        notifier = FakeNotifier()
        storage = FakeStorage()

        orig_vals = {
            "PARTIAL_TP_PCT": config.PARTIAL_TP_PCT,
            "PARTIAL_TP_SIZE": config.PARTIAL_TP_SIZE,
            "BREAKEVEN_AFTER_PCT": config.BREAKEVEN_AFTER_PCT,
            "SLIPPAGE_PCT": config.SLIPPAGE_PCT,
            "TRAIL_AFTER_PCT": config.TRAIL_AFTER_PCT,
        }
        try:
            config.PARTIAL_TP_PCT = 10.0
            config.PARTIAL_TP_SIZE = 0.5
            config.BREAKEVEN_AFTER_PCT = 0.5
            config.SLIPPAGE_PCT = 0.0
            config.TRAIL_AFTER_PCT = 0.0
            engine = ExecutionEngine(exchange=None, notifier=notifier, storage=storage)

            # имитируем открытую позицию на $20 (уже списан баланс)
            engine.paper_balance = 80.0
            engine.locked_margin = 20.0
            engine.paper_positions["P/USDT:USDT"] = {
                "entry": 100.0,
                "tp": 150.0,
                "sl": 90.0,
                "start_time": time.time(),
                "symbol": "P/USDT:USDT",
                "peak": 100.0,
                "stake": 20.0,
                "risk_amount": 2.0,
                "fill_entry": 100.0,
                "qty": 0.2,
                "tp1_taken": False,
            }

            tickers = {"P/USDT:USDT": {"last": 111.0}}  # +11% профит
            await engine.monitor_paper_positions(tickers)

            pos = engine.paper_positions["P/USDT:USDT"]
            # Частичная фиксация сняла половину
            self.assertTrue(pos["tp1_taken"])
            self.assertAlmostEqual(pos["stake"], 10.0, places=2)
            self.assertAlmostEqual(pos["qty"], 0.1, places=4)
            # Безубыток подтянут к точке входа
            self.assertEqual(pos["sl"], pos["entry"])
            # Баланс и margin обновились с учётом комиссий
            expected_bal = 80.0 + (10.0 + (11.1 - 10.0 - 0.006 - 0.00666))
            self.assertAlmostEqual(engine.paper_balance, expected_bal, places=2)
            self.assertAlmostEqual(engine.locked_margin, 10.0, places=2)

            # повторный вызов не должен ещё раз списывать частичку
            await engine.monitor_paper_positions(tickers)
            self.assertAlmostEqual(pos["stake"], 10.0, places=2)
        finally:
            for k, v in orig_vals.items():
                setattr(config, k, v)


if __name__ == "__main__":
    asyncio.run(unittest.main())
