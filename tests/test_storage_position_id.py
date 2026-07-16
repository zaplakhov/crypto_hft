import unittest

try:
    import storage
except Exception:
    storage = None


class TestStoragePositionId(unittest.TestCase):
    @unittest.skipIf(storage is None, "storage not available")
    def test_close_by_position_id_targets_correct_row(self):
        s = storage.Storage(":memory:")
        # две открытые сделки по одному символу с разными position_id
        s.log_trade_open(
            symbol="X/USDT:USDT",
            side="buy",
            entry=100.0,
            sl=95.0,
            mode="paper",
            strategy="range",
            position_id="X-1",
        )
        s.log_trade_open(
            symbol="X/USDT:USDT",
            side="buy",
            entry=110.0,
            sl=105.0,
            mode="paper",
            strategy="range",
            position_id="X-2",
        )
        # закрываем ПЕРВУЮ (X-1)
        s.log_trade_close(
            symbol="X/USDT:USDT",
            entry=100.0,
            exit_price=101.0,
            pnl_pct=1.0,
            result="✅ WIN",
            duration_sec=10,
            mode="paper",
            strategy="range",
            position_id="X-1",
        )
        rows = list(s.conn.execute("SELECT position_id, ts_close FROM trades ORDER BY position_id"))
        closed = {r[0]: r[1] for r in rows}
        # X-1 закрыта, X-2 всё ещё открыта
        self.assertIsNotNone(closed["X-1"])
        self.assertIsNone(closed["X-2"])
