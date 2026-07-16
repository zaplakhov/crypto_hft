"""
Тесты для слоя хранилища (SQLite Storage).

Покрывают регрессии, найденные при разборе "фантомных" открытых позиций:
- log_trade_close должен проставлять ts_close (баг: UPDATE ... ORDER BY LIMIT
  невалиден в стандартной сборке движка → закрытие не срабатывало, копились сироты);
- get_stats(since=...) должен ограничивать статистику текущей сессией;
- reset_signals должен чистить только сигналы, не трогая сделки.
"""

import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone

from storage import Storage


def _signal_kwargs(symbol, decision, strategy):
    return dict(
        symbol=symbol,
        trigger="test",
        price=100.0,
        rsi=50.0,
        ob_ratio=1.0,
        spread=0.1,
        vol_delta=0.0,
        price_jump=0.0,
        decision=decision,
        reason="test",
        strategy=strategy,
    )


class TestStorageTradeClose(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".sqlite")
        os.close(fd)
        self.storage = Storage(self.path)

    def tearDown(self):
        try:
            self.storage.conn.close()
        except Exception:
            pass
        os.unlink(self.path)

    def test_close_sets_ts_close_no_orphans(self):
        """После открытия и закрытия сделки не должно оставаться открытых (ts_close IS NULL)."""
        self.storage.log_trade_open("BTC/USDT:USDT", "buy", 100.0, 95.0, mode="paper", strategy="range")

        stats_open = self.storage.get_stats(strategy="range")
        self.assertEqual(stats_open["open_positions"], 1, "После открытия должна быть 1 открытая сделка")

        self.storage.log_trade_close("BTC/USDT:USDT", 100.0, 110.0, 10.0, "✅ TP", 60, mode="paper", strategy="range")

        stats_closed = self.storage.get_stats(strategy="range")
        self.assertEqual(stats_closed["open_positions"], 0, "После закрытия не должно быть открытых сделок (сирот)")
        self.assertEqual(stats_closed["wins"], 1)
        self.assertEqual(stats_closed["losses"], 0)

    def test_close_latest_open_for_symbol(self):
        """Закрытие обновляет самую свежую открытую сделку по символу, а не создаёт дубль."""
        self.storage.log_trade_open("ETH/USDT:USDT", "buy", 10.0, 9.0, mode="paper", strategy="range")
        time.sleep(0.01)
        self.storage.log_trade_open("ETH/USDT:USDT", "buy", 20.0, 18.0, mode="paper", strategy="range")

        self.storage.log_trade_close("ETH/USDT:USDT", 20.0, 22.0, 10.0, "✅ TP", 60, mode="paper", strategy="range")

        stats = self.storage.get_stats(strategy="range")
        # Одна закрыта, одна ещё открыта — сирот-дублей не появилось.
        self.assertEqual(stats["open_positions"], 1)
        self.assertEqual(stats["wins"], 1)


class TestStorageSessionFilter(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".sqlite")
        os.close(fd)
        self.storage = Storage(self.path)

    def tearDown(self):
        try:
            self.storage.conn.close()
        except Exception:
            pass
        os.unlink(self.path)

    def test_since_excludes_old_trades(self):
        """Сделки/сигналы до session_start не должны попадать в статистику сессии."""
        # "Прошлая" сделка + сигнал (до старта сессии)
        self.storage.log_trade_open("OLD/USDT:USDT", "buy", 1.0, 0.9, mode="paper", strategy="range")
        self.storage.log_trade_close("OLD/USDT:USDT", 1.0, 1.1, 10.0, "✅ TP", 60, mode="paper", strategy="range")
        self.storage.log_signal(**_signal_kwargs("OLD/USDT:USDT", "accepted", "range"))

        # Граница сессии — строго в будущем от прошлых записей
        session_start = (datetime.now(timezone.utc) + timedelta(seconds=1)).isoformat()
        time.sleep(1.1)

        # "Текущая" сделка + сигнал (после старта сессии)
        self.storage.log_trade_open("NEW/USDT:USDT", "buy", 2.0, 1.8, mode="paper", strategy="range")
        self.storage.log_trade_close("NEW/USDT:USDT", 2.0, 2.2, 10.0, "✅ TP", 60, mode="paper", strategy="range")
        self.storage.log_signal(**_signal_kwargs("NEW/USDT:USDT", "accepted", "range"))

        # Вся история: 2 win, 2 accepted-сигнала
        full = self.storage.get_stats(strategy="range")
        self.assertEqual(full["wins"], 2)
        self.assertEqual(full["signals"].get("accepted", 0), 2)

        # Сессия: только "текущая" запись
        session = self.storage.get_stats(strategy="range", since=session_start)
        self.assertEqual(session["wins"], 1, "В сессию должна попасть только сделка после session_start")
        self.assertEqual(session["signals"].get("accepted", 0), 1)


class TestStorageResetSignals(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".sqlite")
        os.close(fd)
        self.storage = Storage(self.path)

    def tearDown(self):
        try:
            self.storage.conn.close()
        except Exception:
            pass
        os.unlink(self.path)

    def test_reset_signals_keeps_trades(self):
        """reset_signals чистит сигналы, но сохраняет сделки для анализа."""
        self.storage.log_trade_open("BTC/USDT:USDT", "buy", 100.0, 95.0, mode="paper", strategy="range")
        self.storage.log_trade_close("BTC/USDT:USDT", 100.0, 110.0, 10.0, "✅ TP", 60, mode="paper", strategy="range")
        self.storage.log_signal(**_signal_kwargs("BTC/USDT:USDT", "rejected", "range"))

        self.storage.reset_signals()

        stats = self.storage.get_stats(strategy="range")
        self.assertEqual(sum(stats["signals"].values()), 0, "Сигналы должны быть очищены")
        self.assertEqual(stats["wins"], 1, "Сделки должны сохраниться")


if __name__ == "__main__":
    unittest.main()
