import json
import sqlite3
from datetime import datetime
from typing import Any, Dict, Optional


def utc_now_iso() -> str:
    return datetime.utcnow().isoformat()


class Storage:
    """
    Легковесный слой хранения на SQLite:
    - signals: все сработавшие триггеры и решение фильтров
    - trades: открытие/закрытие сделок (paper/real)
    - logs: технические события
    """

    def __init__(self, path: str):
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.execute("PRAGMA journal_mode=WAL;")
        self.conn.execute("PRAGMA synchronous=NORMAL;")
        self._init_schema()

    def _init_schema(self):
        self.conn.execute("""
        CREATE TABLE IF NOT EXISTS signals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT,
            symbol TEXT,
            trigger TEXT,
            price REAL,
            rsi REAL,
            ob_ratio REAL,
            spread REAL,
            vol_delta REAL,
            price_jump REAL,
            decision TEXT,
            reason TEXT,
            zscore REAL,
            rejection_reasons TEXT,
            filter_results TEXT
        )
        """)
        # Миграция: добавляем новые колонки если их нет
        try:
            self.conn.execute("ALTER TABLE signals ADD COLUMN zscore REAL")
        except Exception:
            pass
        try:
            self.conn.execute("ALTER TABLE signals ADD COLUMN rejection_reasons TEXT")
        except Exception:
            pass
        try:
            self.conn.execute("ALTER TABLE signals ADD COLUMN filter_results TEXT")
        except Exception:
            pass
        try:
            self.conn.execute("ALTER TABLE signals ADD COLUMN strategy TEXT")
        except Exception:
            pass
        self.conn.execute("""
        CREATE TABLE IF NOT EXISTS trades (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts_open TEXT,
            ts_close TEXT,
            symbol TEXT,
            side TEXT,
            entry REAL,
            exit REAL,
            sl REAL,
            tp REAL,
            tp1 REAL,
            tp2 REAL,
            sl_after_tp1 REAL,
            entry_quality REAL,
            plan_mode TEXT,
            tp1_taken INTEGER,
            tp2_taken INTEGER,
            exit_reason_detail TEXT,
            pnl_pct REAL,
            result TEXT,
            duration_sec INTEGER,
            mode TEXT,
            reason TEXT
        )
        """)
        # Миграция: добавляем новые колонки если их нет
        try:
            self.conn.execute("ALTER TABLE trades ADD COLUMN tp1 REAL")
        except Exception:
            pass
        try:
            self.conn.execute("ALTER TABLE trades ADD COLUMN tp2 REAL")
        except Exception:
            pass
        try:
            self.conn.execute("ALTER TABLE trades ADD COLUMN sl_after_tp1 REAL")
        except Exception:
            pass
        try:
            self.conn.execute("ALTER TABLE trades ADD COLUMN entry_quality REAL")
        except Exception:
            pass
        try:
            self.conn.execute("ALTER TABLE trades ADD COLUMN plan_mode TEXT")
        except Exception:
            pass
        try:
            self.conn.execute("ALTER TABLE trades ADD COLUMN tp1_taken INTEGER")
        except Exception:
            pass
        try:
            self.conn.execute("ALTER TABLE trades ADD COLUMN tp2_taken INTEGER")
        except Exception:
            pass
        try:
            self.conn.execute("ALTER TABLE trades ADD COLUMN exit_reason_detail TEXT")
        except Exception:
            pass
        try:
            self.conn.execute("ALTER TABLE trades ADD COLUMN strategy TEXT")
        except Exception:
            pass
        try:
            self.conn.execute("ALTER TABLE trades ADD COLUMN position_id TEXT")
        except Exception:
            pass
        self.conn.execute("""
        CREATE TABLE IF NOT EXISTS logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT,
            level TEXT,
            message TEXT,
            context TEXT
        )
        """)
        self.conn.execute("""
        CREATE TABLE IF NOT EXISTS health (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            ts TEXT
        )
        """)
        self.conn.commit()

    def log_signal(
        self,
        symbol: str,
        trigger: str,
        price: float,
        rsi: float,
        ob_ratio: float,
        spread: float,
        vol_delta: float,
        price_jump: float,
        decision: str,
        reason: str,
        market_regime: Optional[str] = None,
        trend_1h: Optional[str] = None,
        trend_4h: Optional[str] = None,
        spike_cluster_count: Optional[int] = None,
        obi_improvement: Optional[bool] = None,
        zscore: Optional[float] = None,
        rejection_reasons: Optional[Dict[str, Any]] = None,
        filter_results: Optional[Dict[str, Any]] = None,
        strategy: Optional[str] = None,
    ):
        # Добавляем новые поля в reason если они есть (для обратной совместимости)
        enhanced_reason = reason
        if market_regime:
            enhanced_reason += f" | Regime: {market_regime}"
        if trend_1h:
            enhanced_reason += f" | 1h: {trend_1h}"
        if trend_4h:
            enhanced_reason += f" | 4h: {trend_4h}"
        if spike_cluster_count is not None:
            enhanced_reason += f" | Cluster: {spike_cluster_count}"
        if obi_improvement:
            enhanced_reason += " | OBI↑"

        # Сериализация JSON полей
        import json

        try:
            import numpy as np

            HAS_NUMPY = True
        except ImportError:
            HAS_NUMPY = False
            np = None

        def convert_to_native(obj):
            """Конвертирует numpy типы в стандартные Python типы для JSON сериализации."""
            if HAS_NUMPY:
                if isinstance(obj, (np.integer, np.int64, np.int32)):
                    return int(obj)
                elif isinstance(obj, (np.floating, np.float64, np.float32)):
                    return float(obj)
                elif isinstance(obj, np.bool_):
                    return bool(obj)
                elif isinstance(obj, np.ndarray):
                    return obj.tolist()
            # Обработка стандартных типов и вложенных структур
            if isinstance(obj, bool):
                return bool(obj)
            elif isinstance(obj, dict):
                return {key: convert_to_native(value) for key, value in obj.items()}
            elif isinstance(obj, (list, tuple)):
                return [convert_to_native(item) for item in obj]
            return obj

        rejection_reasons_json = None
        filter_results_json = None

        if rejection_reasons:
            try:
                rejection_reasons_converted = convert_to_native(rejection_reasons)
                rejection_reasons_json = json.dumps(rejection_reasons_converted)
            except (TypeError, ValueError) as e:
                # Если не удалось сериализовать, сохраняем как строку
                rejection_reasons_json = json.dumps({"error": str(e), "raw": str(rejection_reasons)})

        if filter_results:
            try:
                filter_results_converted = convert_to_native(filter_results)
                filter_results_json = json.dumps(filter_results_converted)
            except (TypeError, ValueError) as e:
                # Если не удалось сериализовать, сохраняем как строку
                filter_results_json = json.dumps({"error": str(e), "raw": str(filter_results)})

        self.conn.execute(
            """INSERT INTO signals(ts, symbol, trigger, price, rsi, ob_ratio, spread, vol_delta, price_jump,
               decision, reason, zscore, rejection_reasons, filter_results, strategy)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                utc_now_iso(),
                symbol,
                trigger,
                price,
                rsi,
                ob_ratio,
                spread,
                vol_delta,
                price_jump,
                decision,
                enhanced_reason,
                zscore,
                rejection_reasons_json,
                filter_results_json,
                strategy,
            ),
        )
        self.conn.commit()

    def log_trade_open(
        self,
        symbol: str,
        side: str,
        entry: float,
        sl: float,
        tp: Optional[float] = None,
        tp1: Optional[float] = None,
        tp2: Optional[float] = None,
        sl_after_tp1: Optional[float] = None,
        entry_quality: Optional[float] = None,
        plan_mode: Optional[str] = None,
        mode: str = "paper",
        reason: str = "",
        strategy: Optional[str] = None,
        position_id: Optional[str] = None,
    ):
        self.conn.execute(
            """INSERT INTO trades(ts_open, symbol, side, entry, sl, tp, tp1, tp2,
               sl_after_tp1, entry_quality, plan_mode, mode, reason, strategy, position_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                utc_now_iso(),
                symbol,
                side,
                entry,
                sl,
                tp,
                tp1,
                tp2,
                sl_after_tp1,
                entry_quality,
                plan_mode,
                mode,
                reason,
                strategy,
                position_id,
            ),
        )
        self.conn.commit()

    def log_trade_close(
        self,
        symbol: str,
        entry: float,
        exit_price: float,
        pnl_pct: float,
        result: str,
        duration_sec: int,
        tp1_taken: Optional[bool] = None,
        tp2_taken: Optional[bool] = None,
        exit_reason_detail: Optional[str] = None,
        mode: str = "paper",
        reason: str = "",
        strategy: Optional[str] = None,
        position_id: Optional[str] = None,
    ):
        # Обновляем существующую запись. Если передан position_id — закрываем
        # именно эту позицию (важно при нескольких открытых сделках по символу).
        # Иначе — прежнее поведение: последняя открытая сделка по symbol.
        # ORDER BY/LIMIT в UPDATE недоступны в стандартной сборке SQLite —
        # выбираем id самой свежей открытой сделки через подзапрос.
        if position_id is not None:
            self.conn.execute(
                """UPDATE trades SET ts_close = ?, exit = ?, pnl_pct = ?, result = ?,
                   duration_sec = ?, tp1_taken = ?, tp2_taken = ?, exit_reason_detail = ?,
                   mode = ?, reason = ?, strategy = COALESCE(?, strategy)
                   WHERE id = (
                       SELECT id FROM trades
                       WHERE position_id = ? AND ts_close IS NULL
                       ORDER BY ts_open DESC LIMIT 1
                   )""",
                (
                    utc_now_iso(),
                    exit_price,
                    pnl_pct,
                    result,
                    duration_sec,
                    int(tp1_taken) if tp1_taken is not None else None,
                    int(tp2_taken) if tp2_taken is not None else None,
                    exit_reason_detail,
                    mode,
                    reason,
                    strategy,
                    position_id,
                ),
            )
        else:
            self.conn.execute(
                """UPDATE trades SET ts_close = ?, exit = ?, pnl_pct = ?, result = ?,
                   duration_sec = ?, tp1_taken = ?, tp2_taken = ?, exit_reason_detail = ?,
                   mode = ?, reason = ?, strategy = COALESCE(?, strategy)
                   WHERE id = (
                       SELECT id FROM trades
                       WHERE symbol = ? AND ts_close IS NULL
                       ORDER BY ts_open DESC LIMIT 1
                   )""",
                (
                    utc_now_iso(),
                    exit_price,
                    pnl_pct,
                    result,
                    duration_sec,
                    int(tp1_taken) if tp1_taken is not None else None,
                    int(tp2_taken) if tp2_taken is not None else None,
                    exit_reason_detail,
                    mode,
                    reason,
                    strategy,
                    symbol,
                ),
            )
        self.conn.commit()

    def log_event(self, level: str, message: str, context: Optional[Dict[str, Any]] = None):
        payload = json.dumps(context or {}, ensure_ascii=False)
        self.conn.execute(
            "INSERT INTO logs(ts, level, message, context) VALUES (?, ?, ?, ?)",
            (utc_now_iso(), level, message, payload),
        )
        self.conn.commit()

    def reset_stats(self):
        """Очистить историю сигналов и сделок."""
        self.conn.execute("DELETE FROM trades")
        self.conn.execute("DELETE FROM signals")
        self.conn.commit()

    def reset_signals(self):
        """Очистить только историю сигналов (сделки сохраняем для анализа)."""
        self.conn.execute("DELETE FROM signals")
        self.conn.commit()

    def reset_stats_by_strategy(self, strategy: str):
        """
        Очистить историю сигналов и сделок для конкретной стратегии.

        Args:
            strategy: Имя стратегии ('spike', 'range', 'mean_reversion', 'micro_trend')
        """
        # Удаляем только закрытые сделки (открытые не трогаем)
        self.conn.execute("DELETE FROM trades WHERE strategy = ? AND ts_close IS NOT NULL", (strategy,))
        self.conn.execute("DELETE FROM signals WHERE strategy = ?", (strategy,))
        self.conn.commit()

    def get_stats_by_strategy(self, strategy: Optional[str] = None, since: Optional[str] = None):
        """
        Получить статистику по стратегии или общую.

        Args:
            strategy: Имя стратегии или None для общей статистики
            since: ISO-время старта сессии; если задано — учитываются только
                   сигналы/сделки, начавшиеся не раньше него (статистика "текущей сессии")

        Returns:
            dict: Статистика
        """
        cur = self.conn.cursor()
        stats = {}

        # Динамически собираем WHERE-условия (ts_open для trades, ts для signals).
        trade_conds, sig_conds, tp_base, sp = [], [], [], []
        if strategy:
            trade_conds.append("strategy = ?")
            sig_conds.append("strategy = ?")
            tp_base.append(strategy)
            sp.append(strategy)
        if since:
            trade_conds.append("ts_open >= ?")
            sig_conds.append("ts >= ?")
            tp_base.append(since)
            sp.append(since)

        def _clause(conds):
            return (" AND " + " AND ".join(conds)) if conds else ""

        def _where(conds):
            return (" WHERE " + " AND ".join(conds)) if conds else ""

        cur.execute(f"SELECT decision, COUNT(*) FROM signals{_where(sig_conds)} GROUP BY decision", tuple(sp))
        stats["signals"] = {row[0] or "unknown": row[1] for row in cur.fetchall()}
        cur.execute(
            f"SELECT result, COUNT(*) FROM trades WHERE ts_close IS NOT NULL{_clause(trade_conds)} GROUP BY result",
            tuple(tp_base),
        )
        stats["trades"] = {row[0] or "unknown": row[1] for row in cur.fetchall()}
        cur.execute(f"SELECT AVG(pnl_pct) FROM trades WHERE pnl_pct IS NOT NULL{_clause(trade_conds)}", tuple(tp_base))
        avg = cur.fetchone()[0]
        stats["avg_pnl"] = avg if avg is not None else 0.0
        cur.execute(f"SELECT COUNT(*) FROM trades WHERE ts_close IS NULL{_clause(trade_conds)}", tuple(tp_base))
        stats["open_positions"] = cur.fetchone()[0]
        cur.execute(f"SELECT COUNT(*) FROM trades WHERE result LIKE '✅%'{_clause(trade_conds)}", tuple(tp_base))
        wins = cur.fetchone()[0]
        cur.execute(f"SELECT COUNT(*) FROM trades WHERE result LIKE '❌%'{_clause(trade_conds)}", tuple(tp_base))
        losses = cur.fetchone()[0]

        total = wins + losses
        stats["wins"] = wins
        stats["losses"] = losses
        stats["winrate"] = (wins / total * 100) if total else 0.0
        return stats

    def get_all_strategies_stats(self):
        """
        Получить статистику по всем стратегиям отдельно.

        Returns:
            dict: {strategy_name: stats_dict}
        """
        strategies = ["spike", "range", "mean_reversion", "micro_trend"]
        result = {}
        for strategy in strategies:
            result[strategy] = self.get_stats_by_strategy(strategy)
        return result

    def heartbeat(self):
        self.conn.execute("INSERT OR REPLACE INTO health(id, ts) VALUES (1, ?)", (utc_now_iso(),))
        self.conn.commit()

    def get_health(self):
        cur = self.conn.cursor()
        cur.execute("SELECT ts FROM health WHERE id = 1")
        row = cur.fetchone()
        if not row:
            return {"ok": False, "age_sec": None}
        ts = datetime.fromisoformat(row[0])
        age = (datetime.utcnow() - ts).total_seconds()
        return {"ok": age < 60, "age_sec": age}

    def get_stats(self, strategy: Optional[str] = None, since: Optional[str] = None):
        """
        Получить статистику (общую или по стратегии).

        Args:
            strategy: Имя стратегии или None для общей статистики
            since: ISO-время старта сессии; если задано — только текущая сессия

        Returns:
            dict: Статистика
        """
        return self.get_stats_by_strategy(strategy, since=since)
