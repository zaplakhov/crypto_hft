# Несколько paper-позиций по одной монете — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Разрешить несколько независимых paper-позиций по одной монете, чтобы каждый принятый сигнал открывал отдельную позицию с корректным учётом баланса, отображением и закрытием в Telegram и логированием open/close в БД.

**Architecture:** `ExecutionEngine.paper_positions` переводится с `dict[symbol → pos]` на `dict[position_id → pos]`, где `position_id` — человекочитаемый уникальный ключ вида `XLM-1`, `XLM-2`. Символ читается из `pos["symbol"]`. В таблицу `trades` добавляется колонка `position_id`, по которой закрывается именно нужная запись. Telegram показывает каждую позицию отдельно с кнопкой закрытия по `position_id`.

**Tech Stack:** Python 3, asyncio, SQLite (`storage.py`) + PostgreSQL (`storage_pg.py`), unittest через pytest, Telegram Bot API (raw HTTP).

## Global Constraints

- Язык кода/идентификаторов — английский; комментарии и сообщения — русский (правило проекта).
- НЕ добавлять `Co-Authored-By: Claude` (или любую AI-атрибуцию) в коммиты.
- `PAPER_TRADING` не трогать — работаем только в бумажном режиме.
- Миграции БД идемпотентны: SQLite — `try/except` вокруг `ALTER TABLE ... ADD COLUMN`; PostgreSQL — `ADD COLUMN IF NOT EXISTS` в `try/except`.
- Перед завершением: `ruff check .` и `ruff format .` должны проходить; `python -m pytest tests/` — зелёный.

---

### Task 1: Миграция БД — колонка `position_id` в `trades` (оба бэкенда)

**Files:**
- Modify: `storage.py:288` (блок миграций `trades`, рядом со строкой `ALTER TABLE trades ADD COLUMN strategy TEXT`)
- Modify: `storage_pg.py:161` (блок миграций, рядом с `ADD COLUMN IF NOT EXISTS strategy TEXT`)

**Interfaces:**
- Produces: колонка `trades.position_id TEXT`, создаётся идемпотентно при инициализации обоих хранилищ.

- [ ] **Step 1: Добавить миграцию в SQLite**

В `storage.py`, в блоке миграций таблицы `trades` (после существующих `try/except` для `ALTER TABLE trades ADD COLUMN ...`, ориентир — строка со `strategy TEXT`), добавить:

```python
        try:
            self.conn.execute("ALTER TABLE trades ADD COLUMN position_id TEXT")
        except Exception:
            pass
```

- [ ] **Step 2: Добавить миграцию в PostgreSQL**

В `storage_pg.py`, в том же блоке миграций (после `ADD COLUMN IF NOT EXISTS strategy TEXT`), добавить:

```python
            try:
                cur.execute("ALTER TABLE trades ADD COLUMN IF NOT EXISTS position_id TEXT")
            except Exception:
                pass
```

- [ ] **Step 3: Проверить, что схема инициализируется без ошибок**

Run: `python -c "import storage; s = storage.Storage(':memory:'); print([r[1] for r in s.conn.execute('PRAGMA table_info(trades)')])"`
Expected: в списке колонок присутствует `position_id`.

- [ ] **Step 4: Commit**

```bash
git add storage.py storage_pg.py
git commit -m "feat(storage): колонка position_id в trades (SQLite + PG)"
```

---

### Task 2: `log_trade_open` / `log_trade_close` принимают и используют `position_id`

**Files:**
- Modify: `storage.py:251-332` (`log_trade_open`, `log_trade_close`)
- Modify: `storage_pg.py:384-...` (`log_trade_open`, `log_trade_close`)
- Test: `tests/test_storage_position_id.py` (создать)

**Interfaces:**
- Consumes: колонка `trades.position_id` (Task 1).
- Produces:
  - `log_trade_open(..., position_id: Optional[str] = None)` — записывает `position_id` в новую запись.
  - `log_trade_close(..., position_id: Optional[str] = None)` — при переданном `position_id` закрывает `WHERE position_id = ? AND ts_close IS NULL`; при `None` — прежнее поведение (последняя открытая по symbol).

- [ ] **Step 1: Написать падающий тест (SQLite)**

Создать `tests/test_storage_position_id.py`:

```python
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
        s.log_trade_open(symbol="X/USDT:USDT", side="buy", entry=100.0, sl=95.0,
                         mode="paper", strategy="range", position_id="X-1")
        s.log_trade_open(symbol="X/USDT:USDT", side="buy", entry=110.0, sl=105.0,
                         mode="paper", strategy="range", position_id="X-2")
        # закрываем ПЕРВУЮ (X-1)
        s.log_trade_close(symbol="X/USDT:USDT", entry=100.0, exit_price=101.0,
                          pnl_pct=1.0, result="✅ WIN", duration_sec=10,
                          mode="paper", strategy="range", position_id="X-1")
        rows = list(s.conn.execute(
            "SELECT position_id, ts_close FROM trades ORDER BY position_id"))
        closed = {r[0]: r[1] for r in rows}
        # X-1 закрыта, X-2 всё ещё открыта
        self.assertIsNotNone(closed["X-1"])
        self.assertIsNone(closed["X-2"])
```

- [ ] **Step 2: Запустить тест — убедиться, что падает**

Run: `python -m pytest tests/test_storage_position_id.py -v`
Expected: FAIL — `log_trade_open()` не принимает `position_id` (TypeError) или `X-2` тоже закрыта.

- [ ] **Step 3: Обновить `log_trade_open` (SQLite)**

В `storage.py` в сигнатуру `log_trade_open` добавить параметр `position_id: Optional[str] = None` (последним), и включить его в INSERT:

```python
        self.conn.execute(
            """INSERT INTO trades(ts_open, symbol, side, entry, sl, tp, tp1, tp2,
               sl_after_tp1, entry_quality, plan_mode, mode, reason, strategy, position_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                utc_now_iso(), symbol, side, entry, sl, tp, tp1, tp2,
                sl_after_tp1, entry_quality, plan_mode, mode, reason, strategy,
                position_id,
            ),
        )
        self.conn.commit()
```

- [ ] **Step 4: Обновить `log_trade_close` (SQLite)**

В `storage.py` в сигнатуру `log_trade_close` добавить `position_id: Optional[str] = None` (последним). Заменить тело на выбор ветви по наличию `position_id`:

```python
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
                    utc_now_iso(), exit_price, pnl_pct, result,
                    duration_sec,
                    int(tp1_taken) if tp1_taken is not None else None,
                    int(tp2_taken) if tp2_taken is not None else None,
                    exit_reason_detail, mode, reason, strategy,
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
                    utc_now_iso(), exit_price, pnl_pct, result,
                    duration_sec,
                    int(tp1_taken) if tp1_taken is not None else None,
                    int(tp2_taken) if tp2_taken is not None else None,
                    exit_reason_detail, mode, reason, strategy,
                    symbol,
                ),
            )
        self.conn.commit()
```

- [ ] **Step 5: Запустить тест — убедиться, что проходит**

Run: `python -m pytest tests/test_storage_position_id.py -v`
Expected: PASS.

- [ ] **Step 6: Обновить PG-бэкенд симметрично**

В `storage_pg.py`:
- `log_trade_open`: добавить `position_id: Optional[str] = None` в сигнатуру; в оба INSERT (основной и retry после `setval`) добавить колонку `position_id` и значение `position_id` (заменить список колонок на `..., strategy, position_id` и добавить ещё один `%s` + значение в кортеж).
- `log_trade_close`: добавить `position_id: Optional[str] = None` в сигнатуру; в основном UPDATE, когда `position_id is not None`, заменить условие подзапроса `WHERE symbol = %s AND ts_close IS NULL` на `WHERE position_id = %s AND ts_close IS NULL` и передавать `position_id` вместо `symbol`; при `position_id is None` оставить прежнее по `symbol`.

- [ ] **Step 7: ruff (только изменённые файлы) + весь набор тестов**

Репо имеет предсуществующий lint-долг в чужих файлах — линтуем только изменённые.

Run: `ruff check storage.py storage_pg.py tests/test_storage_position_id.py && ruff format storage.py storage_pg.py tests/test_storage_position_id.py && python -m pytest tests/ -q`
Expected: без ошибок по этим файлам, тесты зелёные.

- [ ] **Step 8: Commit**

```bash
git add storage.py storage_pg.py tests/test_storage_position_id.py
git commit -m "feat(storage): закрытие сделки по position_id (fallback на symbol)"
```

---

### Task 3: `ExecutionEngine` — ключ `position_id`, генерация и проброс в БД

**Files:**
- Modify: `core/execution.py:62` (`__init__` — счётчик), `:256-299` (`execute_trade` — генерация pid, ключ, `log_trade_open`), `:365-478` (`_finalize_position` — сигнатура, `log_trade_close`, `del`), `:480-629` (`monitor_paper_positions` — итерация), `:631-646` (`force_close_all`, `force_close_symbol`, новый `force_close_position`)
- Test: `tests/test_multi_position.py` (создать)

**Interfaces:**
- Consumes: `storage.log_trade_open(..., position_id=...)`, `storage.log_trade_close(..., position_id=...)` (Task 2).
- Produces:
  - `self.paper_positions: dict[str, dict]` с ключом `position_id`; каждый `pos` содержит `pos["symbol"]` и `pos["position_id"]`.
  - `_finalize_position(self, position_id, current_price, result, reason_tag)` — закрывает по `position_id`.
  - `force_close_symbol(self, symbol, tickers, reason)` — закрывает ВСЕ позиции с `pos["symbol"] == symbol`, возвращает `bool` (True если закрыта хотя бы одна).
  - `force_close_position(self, position_id, tickers, reason)` — закрывает одну позицию по `position_id`, возвращает `bool`.

- [ ] **Step 1: Написать падающий тест на несколько позиций по монете**

Создать `tests/test_multi_position.py`:

```python
import unittest

try:
    import config
    from main import ExecutionEngine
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
```

- [ ] **Step 2: Запустить тест — убедиться, что падает**

Run: `python -m pytest tests/test_multi_position.py -v`
Expected: FAIL — сейчас второй вход перезаписывает первый, `len(paper_positions) == 1`.

- [ ] **Step 3: Добавить счётчик в `__init__`**

В `core/execution.py`, в `__init__` рядом с `self.paper_positions = {}` (строка ~62) добавить:

```python
        self._pos_seq = 0
```

- [ ] **Step 4: Генерация `position_id` и ключ в `execute_trade`**

В `core/execution.py`, в `execute_trade`, непосредственно перед `self.paper_positions[symbol] = {` (строка ~256) вставить генерацию pid:

```python
            self._pos_seq += 1
            base = symbol.split("/")[0]
            position_id = f"{base}-{self._pos_seq}"
```

Заменить `self.paper_positions[symbol] = {` на `self.paper_positions[position_id] = {`, и внутрь словаря (рядом с `"symbol": symbol,`) добавить:

```python
                "position_id": position_id,
```

- [ ] **Step 5: Проброс `position_id` в `log_trade_open`**

В том же `execute_trade`, в вызове `self.storage.log_trade_open(...)` (строка ~285) добавить последним аргументом:

```python
                position_id=position_id,
```

- [ ] **Step 6: `_finalize_position` — работать по `position_id`**

В `core/execution.py` заменить сигнатуру `async def _finalize_position(self, symbol, current_price, result, reason_tag):` на:

```python
    async def _finalize_position(self, position_id, current_price, result, reason_tag):
        pos = self.paper_positions.get(position_id)
        if not pos:
            return
        symbol = pos["symbol"]
```

В конце метода заменить `del self.paper_positions[symbol]` на `del self.paper_positions[position_id]`, а в вызове `self.storage.log_trade_close(...)` добавить `position_id=position_id,`. Остальное тело метода уже использует локальную `symbol` (теперь из `pos`), менять не нужно.

- [ ] **Step 7: `monitor_paper_positions` — итерация по `position_id`**

В `core/execution.py`, в `monitor_paper_positions` заменить:

```python
        for symbol in list(self.paper_positions.keys()):
            if symbol not in tickers:
                continue
            pos = self.paper_positions[symbol]
            current_price = tickers[symbol]["last"]
```

на:

```python
        for position_id in list(self.paper_positions.keys()):
            pos = self.paper_positions[position_id]
            symbol = pos["symbol"]
            if symbol not in tickers:
                continue
            current_price = tickers[symbol]["last"]
```

Далее в этом методе все вызовы `await self._finalize_position(symbol, ...)` заменить на `await self._finalize_position(position_id, ...)` (их несколько: TP, SL, range_timeout, timeout). Переменные `main_tp`/`current_sl` передаются как цена — остаются как есть (первый аргумент — pid).

- [ ] **Step 8: `force_close_all` / `force_close_symbol` / новый `force_close_position`**

В `core/execution.py` заменить `force_close_all` и `force_close_symbol` и добавить `force_close_position`:

```python
    async def force_close_all(self, tickers, reason="manual_close_all"):
        """Принудительно закрыть все позиции."""
        for position_id in list(self.paper_positions.keys()):
            pos = self.paper_positions.get(position_id)
            if not pos:
                continue
            price = tickers.get(pos["symbol"], {}).get("last")
            if price:
                await self._finalize_position(position_id, price, "⚠️ CLOSED MANUAL", reason)

    async def force_close_symbol(self, symbol, tickers, reason="manual_close"):
        """Принудительно закрыть ВСЕ позиции по символу."""
        closed_any = False
        for position_id in list(self.paper_positions.keys()):
            pos = self.paper_positions.get(position_id)
            if not pos or pos["symbol"] != symbol:
                continue
            price = tickers.get(symbol, {}).get("last")
            if not price:
                continue
            await self._finalize_position(position_id, price, "⚠️ CLOSED MANUAL", reason)
            closed_any = True
        return closed_any

    async def force_close_position(self, position_id, tickers, reason="manual_close"):
        """Принудительно закрыть одну позицию по её position_id."""
        pos = self.paper_positions.get(position_id)
        if not pos:
            return False
        price = tickers.get(pos["symbol"], {}).get("last")
        if not price:
            return False
        await self._finalize_position(position_id, price, "⚠️ CLOSED MANUAL", reason)
        return True
```

- [ ] **Step 9: Запустить новый тест — убедиться, что проходит**

Run: `python -m pytest tests/test_multi_position.py -v`
Expected: PASS.

- [ ] **Step 10: Прогнать существующие тесты исполнения**

Run: `python -m pytest tests/test_execution.py tests/test_execution_side.py -v`
Expected: PASS. Эти тесты кладут позиции с произвольным строковым ключом и задают `pos["symbol"]`, поэтому итерация по ключу как по `position_id` + чтение символа из `pos` совместимы. Если какой-то тест обращается к `_finalize_position(symbol, ...)` напрямую и упадёт — поправить вызов на ключ, под которым позиция лежит в `paper_positions`.

- [ ] **Step 11: Commit**

```bash
git add core/execution.py tests/test_multi_position.py
git commit -m "feat(execution): независимые позиции по position_id, close по symbol/pid"
```

---

### Task 4: `core/engine.py` — мониторинг собирает символы из `pos["symbol"]`

**Files:**
- Modify: `core/engine.py:1281-1291` (сбор символов для тикеров в WebSocket-мониторинге)

**Interfaces:**
- Consumes: `self.executor.paper_positions` с ключом `position_id` и `pos["symbol"]` (Task 3).

- [ ] **Step 1: Заменить сбор ключей на сбор уникальных символов**

В `core/engine.py`, в `monitor_positions` заменить:

```python
                            symbols_to_check = list(self.executor.paper_positions.keys())
```

на:

```python
                            symbols_to_check = list(
                                {pos["symbol"] for pos in self.executor.paper_positions.values()}
                            )
```

Остальной цикл (`for symbol in symbols_to_check`, `get_or_create(symbol)`, `tickers[symbol]`) остаётся без изменений — теперь он корректно работает с символами.

- [ ] **Step 2: Проверить импорт/синтаксис модуля**

Run: `python -c "import core.engine"`
Expected: без ошибок импорта.

- [ ] **Step 3: Commit**

```bash
git add core/engine.py
git commit -m "fix(engine): мониторинг позиций собирает символы из pos, не из ключей"
```

---

### Task 5: Telegram — отображение и закрытие по `position_id`

**Files:**
- Modify: `telegram/bot_service.py:209-264` (`/positions` — кнопка по pid), `:578-603` (`handle_callback` — обработка `closepos:` до `close_`)

**Interfaces:**
- Consumes: `self.bot.executor.paper_positions` (ключ `position_id`, `pos["symbol"]`, `pos["position_id"]`), `force_close_position(pid, tickers, reason)`, `force_close_symbol(symbol, tickers, reason)` (Task 3).

- [ ] **Step 1: `/positions` — итерация по (pid, pos), кнопка закрытия по pid**

В `telegram/bot_service.py`, в блоке `/positions` заменить цикл `for idx, (sym, pos) in enumerate(...)`: переменную ключа переименовать в `pid`, а символ брать из `pos["symbol"]`. Конкретно:

```python
            for idx, (pid, pos) in enumerate(self.bot.executor.paper_positions.items(), start=1):
                sym = pos["symbol"]
```

(остальной расчёт PnL/времени/графика внутри цикла использует `sym` — оставить как есть).

Блок позиции `pos_block`: в заголовок добавить `pid`. Заменить строку заголовка:

```python
                    f"<b>{idx}. {pair_label}</b>\n"
```

на:

```python
                    f"<b>{idx}. {pair_label}</b>  <code>#{pid}</code>\n"
```

Кнопку закрытия заменить:

```python
                inline_buttons.append(
                    [
                        {"text": f"🚪 Закрыть #{pid}", "callback_data": f"closepos:{pid}"},
                        {"text": "📈 График", "url": chart_link},
                    ]
                )
```

- [ ] **Step 2: `handle_callback` — обработать `closepos:` РАНЬШЕ `close_`**

В `telegram/bot_service.py`, в `handle_callback`, перед веткой `if callback_data.startswith("close_"):` вставить новую ветку:

```python
            if callback_data.startswith("closepos:"):
                pid = callback_data.split(":", 1)[1]
                if hasattr(self.bot, "exchange"):
                    tickers = await self.bot.exchange.fetch_tickers()
                else:
                    tickers = getattr(self.bot, "current_tickers", {})
                ok = await self.bot.executor.force_close_position(pid, tickers, reason="tg_close_pos")
                if ok:
                    await self.send(f"✅ Позиция #{pid} закрыта")
                else:
                    await self.send(f"❌ Позиция #{pid} не найдена или нет цены")
                return
```

Ветка `close_all` уже выше и не конфликтует (точное сравнение). Ветка `close_` (закрытие всех по символу через `force_close_symbol`) остаётся ниже — `closepos:` не начинается с `close_` (двоеточие вместо подчёркивания), пересечения нет.

- [ ] **Step 3: Проверить синтаксис модуля**

Run: `python -c "import telegram.bot_service"`
Expected: без ошибок импорта.

- [ ] **Step 4: ruff**

Run: `ruff check telegram/bot_service.py && ruff format telegram/bot_service.py`
Expected: без ошибок.

- [ ] **Step 5: Commit**

```bash
git add telegram/bot_service.py
git commit -m "feat(telegram): позиции и закрытие по position_id (кнопка closepos)"
```

---

### Task 6: `tools/backtest.py` — поиск позиции по `pos["symbol"]`

**Files:**
- Modify: `tools/backtest.py:100-111` (цикл мониторинга forward)

**Interfaces:**
- Consumes: `engine.paper_positions` (ключ `position_id`, `pos["symbol"]`) (Task 3).

- [ ] **Step 1: Заменить обращения по symbol на поиск по pos["symbol"]**

В `tools/backtest.py`, в цикле forward-симуляции заменить:

```python
                pos = engine.paper_positions.get(symbol)
                if not pos:
                    break
```

на:

```python
                pos = next(
                    (p for p in engine.paper_positions.values() if p["symbol"] == symbol),
                    None,
                )
                if not pos:
                    break
```

и:

```python
                if symbol not in engine.paper_positions:
                    break
```

на:

```python
                if not any(p["symbol"] == symbol for p in engine.paper_positions.values()):
                    break
```

Строку `await engine._finalize_position(symbol, cur_price, "⚠️ TIMEOUT CLOSE", "timeout")` заменить на закрытие по найденному pid:

```python
                    pid_to_close = next(
                        (k for k, p in engine.paper_positions.items() if p["symbol"] == symbol),
                        None,
                    )
                    if pid_to_close is not None:
                        await engine._finalize_position(pid_to_close, cur_price, "⚠️ TIMEOUT CLOSE", "timeout")
```

- [ ] **Step 2: Проверить синтаксис**

Run: `python -c "import ast; ast.parse(open('tools/backtest.py').read())"`
Expected: без ошибок (модуль опирается на pandas/данные, поэтому проверяем только парсинг).

- [ ] **Step 3: Commit**

```bash
git add tools/backtest.py
git commit -m "fix(backtest): поиск/закрытие позиции по symbol через pos, не по ключу"
```

---

### Task 7: Финальная проверка и документация

**Files:**
- Modify: `README.md` (раздел про Telegram `/positions` и `/close`, кратко про несколько позиций по монете)

**Interfaces:**
- Consumes: всё выше.

- [ ] **Step 1: Полный прогон тестов и линтера по затронутым файлам**

Репо имеет предсуществующий lint-долг (~1118 ruff-ошибок в чужих файлах), поэтому линтуем ТОЛЬКО файлы этой задачи, не весь проект.

Run: `ruff check storage.py storage_pg.py core/execution.py core/engine.py telegram/bot_service.py tools/backtest.py tests/test_storage_position_id.py tests/test_multi_position.py && ruff format --check storage.py storage_pg.py core/execution.py core/engine.py telegram/bot_service.py tools/backtest.py tests/test_storage_position_id.py tests/test_multi_position.py && python -m pytest tests/ -q`
Expected: линтер по перечисленным файлам чистый, все тесты зелёные.

- [ ] **Step 2: Обновить README (Telegram-команды)**

В `README.md`, в описании `/positions` и `/close` добавить одну-две строки: по одной монете теперь может быть несколько независимых позиций; в `/positions` у каждой свой `#id` и отдельная кнопка закрытия; `/close SYMBOL` закрывает все позиции по монете, кнопка «Закрыть #id» — конкретную.

- [ ] **Step 3: Commit**

```bash
git add README.md
git commit -m "docs: несколько позиций по монете — отображение и закрытие в Telegram"
```

---

## Self-Review

**Spec coverage:**
- Смена структуры `dict[symbol]` → `dict[position_id]` — Task 3. ✓
- Формат `XLM-1` через счётчик — Task 3, Step 3-4. ✓
- Лимиты/риск по всем позициям — не меняются (Task 3, Step 4 оставляет логику лимитов). ✓
- Миграция `trades.position_id` (оба бэкенда) — Task 1. ✓
- `log_trade_open`/`log_trade_close` по `position_id` с fallback на symbol — Task 2. ✓
- `_finalize_position`, `monitor_paper_positions`, `force_close_*`, новый `force_close_position` — Task 3. ✓
- `engine.py:1281` сбор символов — Task 4. ✓
- Telegram `/positions` + callback `closepos:` до `close_`; `/close SYMBOL` = все по монете — Task 5. ✓
- `strategy_router` (проверка непустоты) — без изменений, покрыто существующим поведением. ✓
- Тесты + backtest — Task 3 (Step 10), Task 6. ✓

**Placeholder scan:** плейсхолдеров нет — во всех шагах приведён конкретный код и команды.

**Type consistency:** `position_id: Optional[str]` последним аргументом в обоих `log_trade_open`/`log_trade_close`; `_finalize_position(position_id, current_price, result, reason_tag)`; `force_close_position(position_id, tickers, reason)`; `force_close_symbol` возвращает `bool`. Ключ `paper_positions` — строковый `position_id`, символ — `pos["symbol"]`. Согласовано между задачами. ✓
