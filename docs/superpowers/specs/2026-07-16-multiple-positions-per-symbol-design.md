# Несколько paper-позиций по одной монете

Дата: 2026-07-16

## Проблема

`ExecutionEngine.paper_positions` — это `dict[symbol → pos]` (`core/execution.py:62`).
Один символ = одна запись. Повторный принятый сигнал по монете перезаписывает
существующую позицию этим же ключом:

- первая позиция исчезает **без** вызова `log_trade_close` → фантом: в БД
  остаётся «открытая» сделка, которую никто не закроет;
- баланс и `locked_margin` при этом уже дважды списаны на первом и втором входе
  → бумажный баланс искажается;
- в Telegram и `/status` монета видна как одна позиция, хотя фактически входов
  было несколько.

Воспроизведение (из логов 2026-07-16): два `RANGE_BUY XLM/USDT:USDT` подряд
(14:04 и 14:06), Dashboard показывал `Positions: 2`, но по XLM реально жила
только вторая запись; аналогично два `RANGE_SELL EPIC/USDT:USDT`.

## Цель

Каждый принятый сигнал открывает **отдельную независимую** paper-позицию
(свои entry/SL/TP/stake/риск). По одной монете может быть несколько позиций.
Все они корректно учитываются в лимитах, отображаются и закрываются в Telegram,
и корректно логируются open/close в БД.

## Ключевое изменение структуры

`paper_positions: dict[symbol → pos]` → `dict[position_id → pos]`.

- `position_id` — короткий человекочитаемый уникальный ключ формата
  `f"{base}-{seq}"`, где `base` — тикер без котировки (`XLM`, `EPIC`), `seq` —
  монотонный счётчик `self._pos_seq` (инкремент при каждом открытии). Примеры:
  `XLM-1`, `XLM-2`, `EPIC-3`. Счётчик гарантирует уникальность даже при закрытии
  и повторном открытии.
- Символ уже хранится внутри `pos["symbol"]` — везде, где раньше ключ dict
  трактовался как символ, переходим на `pos["symbol"]`.
- Остаёмся на `dict` (а не list): `force_close_position(pid)` и TG-callback —
  O(1), а внешние `.items()` / `len()` в TG/engine/router продолжают работать.

## Изменения по модулям

### `core/execution.py`

- `__init__`: добавить `self._pos_seq = 0`.
- `execute_trade`:
  - лимит `MAX_OPEN_POSITIONS` и суммарный риск (`sum(... .values())`) уже
    считаются по всем позициям — N входов по XLM честно займут N слотов и
    N-долю риск-бюджета. Логику лимитов не меняем.
  - сгенерировать `position_id` (`self._pos_seq += 1; pid = f"{base}-{seq}"`),
    записать `self.paper_positions[pid] = {..., "position_id": pid}` (поле
    `symbol` уже есть).
  - пробросить `position_id` в `storage.log_trade_open(...)`.
- `_finalize_position(position_id, ...)`: работать по ключу `position_id`,
  символ брать из `pos["symbol"]`, пробросить `position_id` в
  `storage.log_trade_close(...)`, в конце `del self.paper_positions[position_id]`.
- `monitor_paper_positions`: итерация `for pid in list(self.paper_positions.keys())`,
  символ — из `pos["symbol"]`, все вызовы `_finalize_position` — по `pid`.
- `force_close_symbol(symbol, ...)`: закрывает **все** позиции, у которых
  `pos["symbol"] == symbol` (используется `/close SYMBOL`).
- `force_close_all(...)`: без изменений по смыслу, итерация по `pid`.
- Новый `force_close_position(position_id, tickers, reason)`: закрывает одну
  позицию по её `position_id` (для TG-кнопки). Цену берёт по `pos["symbol"]`.

### `storage.py` и `storage_pg.py`

- Идемпотентная миграция колонки:
  `ALTER TABLE trades ADD COLUMN position_id TEXT` — тем же try/except-паттерном,
  что и существующие миграции (`storage.py:90+`). В обоих бэкендах.
- `log_trade_open`: принять и записать `position_id`.
- `log_trade_close`: закрывать `WHERE position_id = ?`. Fallback: если
  `position_id` не передан (None) — старое поведение (последняя открытая по
  symbol через подзапрос) для совместимости со старыми открытыми записями,
  созданными до миграции.

### `telegram/bot_service.py`

- `/positions`: перебор `.items()` даёт `(pid, pos)`; заголовок и график —
  из `pos["symbol"]`; показываем `#{pid}`; inline-кнопка
  «🚪 Закрыть #{pid}» с `callback_data=close_pos:{pid}`. Кнопка
  «⚠️ Закрыть все» остаётся.
- Новый обработчик callback `close_pos:{pid}` → `force_close_position(pid)`.
- `/close SYMBOL` → `force_close_symbol(symbol)` (закрывает все по монете),
  `/close_all` → `force_close_all` — сохраняются.
- `/status`, счётчики `len(paper_positions)` — без изменений.

### `core/engine.py`

- Строка ~1281: `symbols_to_check = list(self.executor.paper_positions.keys())`
  теперь отдаёт `position_id`, а не символы. Заменить на сбор символов через
  `pos["symbol"]` (для запроса тикеров). `len(...)` — без изменений.

### `strategies/strategy_router.py`

- Проверка `if open_positions:` (непустота dict) — без изменений.

### Тесты и инструменты

- `tests/test_execution.py`, `tests/test_execution_side.py`: обращения по ключу
  `paper_positions["SYM/USDT:USDT"]` перевести на `position_id`. Добавить тест:
  два `execute_trade` по одному символу → две записи в `paper_positions`,
  оба `log_trade_open` вызваны, при закрытии первой — вторая остаётся.
- `tools/backtest.py`: обращения `paper_positions.get(symbol)` /
  `symbol not in paper_positions` перевести на логику по `pos["symbol"]`.

## Влияние на риск/баланс

Каждый вход независимо резервирует свой `stake`/`risk_amount`, поэтому:
- `MAX_OPEN_POSITIONS` теперь ограничивает суммарное число позиций (включая
  несколько по одной монете) — ожидаемо и корректно;
- суммарный риск-лимит (`MAX_TOTAL_RISK_PCT`) применяется поверх всех позиций.

Это устраняет двойное списание баланса без закрытия — корень исходного бага.

## Вне области

- Averaging / докупка в существующую позицию — не делаем (выбран режим
  независимых позиций).
- Изменение стратегий входа/фильтров — не трогаем.
