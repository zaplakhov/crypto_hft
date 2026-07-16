import json
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import psycopg
from psycopg import InterfaceError, OperationalError


def utc_now_iso() -> str:
    # timezone-aware timestamp to avoid naive/aware subtraction issues
    return datetime.now(timezone.utc).isoformat()


def build_conninfo(config):
    if getattr(config, "PG_DSN", None):
        return config.PG_DSN
    return (
        f"host={config.PG_HOST} port={config.PG_PORT} dbname={config.PG_DATABASE} "
        f"user={config.PG_USER} password={config.PG_PASSWORD} sslmode={getattr(config, 'PG_SSLMODE', 'prefer')}"
    )


class PGStorage:
    """
    Простая синхронная реализация Storage для PostgreSQL.
    Повторяет интерфейс Storage, чтобы мягко переключаться с SQLite.
    """

    def __init__(self, config):
        self.conninfo = build_conninfo(config)
        self.conn = None
        self._connect()
        self._init_schema()

    def _connect(self):
        """(Re)open connection to Postgres."""
        if self.conn:
            try:
                self.conn.close()
            except Exception:
                pass
        self.conn = psycopg.connect(self.conninfo, autocommit=True)

    def _cursor(self):
        """
        Get a fresh cursor, trying to reconnect once on failure.
        Helps when the server drops idle connections.
        """
        try:
            return self.conn.cursor()
        except Exception:
            self._connect()
            return self.conn.cursor()

    def _with_retry(self, fn):
        """
        Execute a callable with a cursor, retrying once on connection errors.
        """
        try:
            return fn(self._cursor())
        except (OperationalError, InterfaceError):
            self._connect()
            return fn(self._cursor())

    def _init_schema(self):
        with self._cursor() as cur:
            cur.execute("""
            CREATE TABLE IF NOT EXISTS signals (
                id SERIAL PRIMARY KEY,
                ts TIMESTAMPTZ,
                symbol TEXT,
                trigger TEXT,
                price DOUBLE PRECISION,
                rsi DOUBLE PRECISION,
                ob_ratio DOUBLE PRECISION,
                spread DOUBLE PRECISION,
                vol_delta DOUBLE PRECISION,
                price_jump DOUBLE PRECISION,
                decision TEXT,
                reason TEXT,
                zscore DOUBLE PRECISION,
                rejection_reasons JSONB,
                filter_results JSONB
            )""")
            # Миграция: добавляем новые колонки если их нет
            try:
                cur.execute("ALTER TABLE signals ADD COLUMN IF NOT EXISTS zscore DOUBLE PRECISION")
            except Exception:
                pass
            try:
                cur.execute("ALTER TABLE signals ADD COLUMN IF NOT EXISTS rejection_reasons JSONB")
            except Exception:
                pass
            try:
                cur.execute("ALTER TABLE signals ADD COLUMN IF NOT EXISTS filter_results JSONB")
            except Exception:
                pass
            try:
                cur.execute("ALTER TABLE signals ADD COLUMN IF NOT EXISTS strategy TEXT")
            except Exception:
                pass
            cur.execute("""
            CREATE TABLE IF NOT EXISTS trades (
                id SERIAL PRIMARY KEY,
                ts_open TIMESTAMPTZ,
                ts_close TIMESTAMPTZ,
                symbol TEXT,
                side TEXT,
                entry DOUBLE PRECISION,
                exit DOUBLE PRECISION,
                sl DOUBLE PRECISION,
                tp DOUBLE PRECISION,
                tp1 DOUBLE PRECISION,
                tp2 DOUBLE PRECISION,
                sl_after_tp1 DOUBLE PRECISION,
                entry_quality DOUBLE PRECISION,
                plan_mode TEXT,
                tp1_taken INTEGER,
                tp2_taken INTEGER,
                exit_reason_detail TEXT,
                pnl_pct DOUBLE PRECISION,
                result TEXT,
                duration_sec INTEGER,
                mode TEXT,
                reason TEXT
            )""")
            # Миграция: добавляем новые колонки если их нет
            try:
                cur.execute("ALTER TABLE trades ADD COLUMN IF NOT EXISTS tp1 DOUBLE PRECISION")
            except Exception:
                pass
            try:
                cur.execute("ALTER TABLE trades ADD COLUMN IF NOT EXISTS tp2 DOUBLE PRECISION")
            except Exception:
                pass
            try:
                cur.execute("ALTER TABLE trades ADD COLUMN IF NOT EXISTS sl_after_tp1 DOUBLE PRECISION")
            except Exception:
                pass
            try:
                cur.execute("ALTER TABLE trades ADD COLUMN IF NOT EXISTS entry_quality DOUBLE PRECISION")
            except Exception:
                pass
            try:
                cur.execute("ALTER TABLE trades ADD COLUMN IF NOT EXISTS plan_mode TEXT")
            except Exception:
                pass
            try:
                cur.execute("ALTER TABLE trades ADD COLUMN IF NOT EXISTS tp1_taken INTEGER")
            except Exception:
                pass
            try:
                cur.execute("ALTER TABLE trades ADD COLUMN IF NOT EXISTS tp2_taken INTEGER")
            except Exception:
                pass
            try:
                cur.execute("ALTER TABLE trades ADD COLUMN IF NOT EXISTS exit_reason_detail TEXT")
            except Exception:
                pass
            try:
                cur.execute("ALTER TABLE trades ADD COLUMN IF NOT EXISTS strategy TEXT")
            except Exception:
                pass
            try:
                cur.execute("ALTER TABLE trades ADD COLUMN IF NOT EXISTS position_id TEXT")
            except Exception:
                pass
            cur.execute("""
            CREATE TABLE IF NOT EXISTS logs (
                id SERIAL PRIMARY KEY,
                ts TIMESTAMPTZ,
                level TEXT,
                message TEXT,
                context JSONB
            )""")
            cur.execute("""
            CREATE TABLE IF NOT EXISTS health (
                id INTEGER PRIMARY KEY,
                ts TIMESTAMPTZ
            )""")

            # Синхронизация последовательностей с максимальными значениями
            # Это исправляет проблему рассинхронизации после ручных вставок
            try:
                cur.execute("""
                    SELECT setval('signals_id_seq', COALESCE((SELECT MAX(id) FROM signals), 1), true);
                """)
                cur.execute("""
                    SELECT setval('trades_id_seq', COALESCE((SELECT MAX(id) FROM trades), 1), true);
                """)
                cur.execute("""
                    SELECT setval('logs_id_seq', COALESCE((SELECT MAX(id) FROM logs), 1), true);
                """)
            except Exception:
                # Если последовательности еще не существуют, это нормально
                pass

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

        def _do(cur):
            try:
                # Сериализация JSON полей для PostgreSQL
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

                cur.execute(
                    """INSERT INTO signals(ts, symbol, trigger, price, rsi, ob_ratio, spread, vol_delta, price_jump,
                       decision, reason, zscore, rejection_reasons, filter_results, strategy)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s)""",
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
            except Exception as e:
                # Если ошибка дублирования ключа, синхронизируем последовательность и повторяем
                if "duplicate key" in str(e).lower() or "violates unique constraint" in str(e).lower():
                    try:
                        cur.execute("SELECT setval('signals_id_seq', (SELECT MAX(id) FROM signals), true)")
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
                                rejection_reasons_json = json.dumps({"error": str(e), "raw": str(rejection_reasons)})

                        if filter_results:
                            try:
                                filter_results_converted = convert_to_native(filter_results)
                                filter_results_json = json.dumps(filter_results_converted)
                            except (TypeError, ValueError) as e:
                                filter_results_json = json.dumps({"error": str(e), "raw": str(filter_results)})
                        cur.execute(
                            """INSERT INTO signals(ts, symbol, trigger, price, rsi, ob_ratio, spread, vol_delta, price_jump,
                               decision, reason, zscore, rejection_reasons, filter_results, strategy)
                               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s)""",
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
                    except Exception:
                        # Если все еще ошибка, просто игнорируем (лучше потерять один лог, чем упасть)
                        pass
                else:
                    raise

        self._with_retry(_do)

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
        def _do(cur):
            try:
                cur.execute(
                    """INSERT INTO trades(ts_open, symbol, side, entry, sl, tp, tp1, tp2,
                       sl_after_tp1, entry_quality, plan_mode, mode, reason, strategy, position_id)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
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
            except Exception as e:
                if "duplicate key" in str(e).lower() or "violates unique constraint" in str(e).lower():
                    try:
                        cur.execute("SELECT setval('trades_id_seq', (SELECT MAX(id) FROM trades), true)")
                        cur.execute(
                            """INSERT INTO trades(ts_open, symbol, side, entry, sl, tp, tp1, tp2,
                               sl_after_tp1, entry_quality, plan_mode, mode, reason, strategy, position_id)
                               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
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
                    except Exception:
                        pass
                else:
                    raise

        self._with_retry(_do)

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
        def _do(cur):
            try:
                # Обновляем существующую запись. Если передан position_id — закрываем
                # именно эту позицию (важно при нескольких открытых сделках по символу).
                # Иначе — прежнее поведение: последняя открытая сделка по symbol.
                # PostgreSQL не поддерживает ORDER BY/LIMIT в UPDATE напрямую —
                # выбираем id самой свежей открытой сделки через подзапрос.
                if position_id is not None:
                    cur.execute(
                        """UPDATE trades SET ts_close = %s, exit = %s, pnl_pct = %s, result = %s,
                           duration_sec = %s, tp1_taken = %s, tp2_taken = %s, exit_reason_detail = %s,
                           mode = %s, reason = %s, strategy = COALESCE(%s, strategy)
                           WHERE id = (
                               SELECT id FROM trades
                               WHERE position_id = %s AND ts_close IS NULL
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
                    cur.execute(
                        """UPDATE trades SET ts_close = %s, exit = %s, pnl_pct = %s, result = %s,
                           duration_sec = %s, tp1_taken = %s, tp2_taken = %s, exit_reason_detail = %s,
                           mode = %s, reason = %s, strategy = COALESCE(%s, strategy)
                           WHERE id = (
                               SELECT id FROM trades
                               WHERE symbol = %s AND ts_close IS NULL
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
            except Exception as e:
                # Если обновление не сработало (нет открытой позиции), создаем новую запись
                if "no rows" not in str(e).lower():
                    try:
                        cur.execute(
                            """INSERT INTO trades(ts_close, symbol, entry, exit, pnl_pct, result,
                               duration_sec, tp1_taken, tp2_taken, exit_reason_detail, mode, reason,
                               strategy, position_id)
                               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                            (
                                utc_now_iso(),
                                symbol,
                                entry,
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
                    except Exception:
                        pass
                else:
                    raise

        self._with_retry(_do)

    def log_event(self, level: str, message: str, context: Optional[Dict[str, Any]] = None):
        payload = json.dumps(context or {}, ensure_ascii=False)

        def _do(cur):
            try:
                cur.execute(
                    "INSERT INTO logs(ts, level, message, context) VALUES (%s, %s, %s, %s)",
                    (utc_now_iso(), level, message, payload),
                )
            except Exception as e:
                if "duplicate key" in str(e).lower() or "violates unique constraint" in str(e).lower():
                    try:
                        cur.execute("SELECT setval('logs_id_seq', (SELECT MAX(id) FROM logs), true)")
                        cur.execute(
                            "INSERT INTO logs(ts, level, message, context) VALUES (%s, %s, %s, %s)",
                            (utc_now_iso(), level, message, payload),
                        )
                    except Exception:
                        pass
                else:
                    raise

        self._with_retry(_do)

    def heartbeat(self):
        def _do(cur):
            cur.execute(
                "INSERT INTO health(id, ts) VALUES (1, %s) ON CONFLICT (id) DO UPDATE SET ts = EXCLUDED.ts",
                (utc_now_iso(),),
            )

        self._with_retry(_do)

    def get_health(self):
        def _do(cur):
            cur.execute("SELECT ts FROM health WHERE id = 1")
            return cur.fetchone()

        row = self._with_retry(_do)
        if not row:
            return {"ok": False, "age_sec": None}
        ts = row[0]
        if isinstance(ts, str):
            ts = datetime.fromisoformat(ts)
        if ts.tzinfo:
            now = datetime.now(ts.tzinfo)
        else:
            now = datetime.utcnow()
        age = (now - ts).total_seconds()
        return {"ok": age < 60, "age_sec": age}

    def get_stats(self, strategy: Optional[str] = None, since: Optional[str] = None):
        """
        Получить статистику (общую или по стратегии).

        Args:
            strategy: Имя стратегии или None для общей статистики
            since: ISO-время старта сессии; если задано — учитываются только
                   сигналы/сделки, начавшиеся не раньше него (статистика "текущей сессии")

        Returns:
            dict: Статистика
        """
        return self.get_stats_by_strategy(strategy, since=since)

    def reset_stats(self):
        def _do(cur):
            cur.execute("DELETE FROM trades")
            cur.execute("DELETE FROM signals")

        self._with_retry(_do)

    def reset_signals(self):
        """Очистить только историю сигналов (сделки сохраняем для анализа)."""

        def _do(cur):
            cur.execute("DELETE FROM signals")

        self._with_retry(_do)

    def reset_stats_by_strategy(self, strategy: str):
        """
        Очистить историю сигналов и сделок для конкретной стратегии.

        Args:
            strategy: Имя стратегии ('spike', 'range', 'mean_reversion', 'micro_trend')
        """

        def _do(cur):
            # Удаляем только закрытые сделки (открытые не трогаем)
            cur.execute("DELETE FROM trades WHERE strategy = %s AND ts_close IS NOT NULL", (strategy,))
            cur.execute("DELETE FROM signals WHERE strategy = %s", (strategy,))

        self._with_retry(_do)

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
        stats = {}

        # Динамически собираем WHERE-условия (ts_open для trades, ts для signals).
        trade_conds, sig_conds = [], []
        if strategy:
            trade_conds.append("strategy = %s")
            sig_conds.append("strategy = %s")
        if since:
            trade_conds.append("ts_open >= %s")
            sig_conds.append("ts >= %s")

        def _clause(conds):
            return (" AND " + " AND ".join(conds)) if conds else ""

        def _where(conds):
            return (" WHERE " + " AND ".join(conds)) if conds else ""

        def _do(cur):
            # signals: фильтруем по strategy/ts
            sp = []
            if strategy:
                sp.append(strategy)
            if since:
                sp.append(since)
            cur.execute(f"SELECT decision, COUNT(*) FROM signals{_where(sig_conds)} GROUP BY decision", tuple(sp))
            stats["signals"] = {row[0] or "unknown": row[1] for row in cur.fetchall()}

            # trades: базовый параметр-набор для strategy/ts_open (в порядке trade_conds)
            tp_base = []
            if strategy:
                tp_base.append(strategy)
            if since:
                tp_base.append(since)

            cur.execute(
                f"SELECT result, COUNT(*) FROM trades WHERE ts_close IS NOT NULL{_clause(trade_conds)} GROUP BY result",
                tuple(tp_base),
            )
            stats["trades"] = {row[0] or "unknown": row[1] for row in cur.fetchall()}
            cur.execute(
                f"SELECT AVG(pnl_pct) FROM trades WHERE pnl_pct IS NOT NULL{_clause(trade_conds)}",
                tuple(tp_base),
            )
            row = cur.fetchone()
            avg = row[0] if row else 0.0
            stats["avg_pnl"] = avg if avg is not None else 0.0
            cur.execute(
                f"SELECT COUNT(*) FROM trades WHERE ts_close IS NULL{_clause(trade_conds)}",
                tuple(tp_base),
            )
            stats["open_positions"] = cur.fetchone()[0]
            cur.execute(
                f"SELECT COUNT(*) FROM trades WHERE result LIKE '✅%%'{_clause(trade_conds)}",
                tuple(tp_base),
            )
            wins = cur.fetchone()[0]
            cur.execute(
                f"SELECT COUNT(*) FROM trades WHERE result LIKE '❌%%'{_clause(trade_conds)}",
                tuple(tp_base),
            )
            losses = cur.fetchone()[0]

            total = wins + losses
            stats["wins"] = wins
            stats["losses"] = losses
            stats["winrate"] = (wins / total * 100) if total else 0.0
            return stats

        return self._with_retry(_do)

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
