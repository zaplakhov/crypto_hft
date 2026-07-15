# Дизайн: переработка стратегии Range Trading (вариант B)

**Дата:** 2026-07-15
**Статус:** утверждён к реализации
**Режим проектирования:** WebSocket как основной, REST не ломаем

## Проблема

Стратегия Range Trading топчется около нуля / уходит в минус. Аудит кода выявил, что
это не вопрос калибровки, а набор логических багов, каждый из которых поодиночке ломает
торговлю. Статистика (`23 принято / 0 отклонено / 0 закрыто / 5 висит`) — прямое следствие.

### Найденные баги (аудит)

- **BUG #1 — шорты не исполняются.** `core/execution.py` написан только под лонг:
  `risk_fraction = (entry - sl)/entry` для sell даёт отрицательное значение → `return False`.
  `side="buy"` захардкожен. Мониторинг (`current_price >= tp`, `<= sl`) — только для лонга.
  Итог: sell-сигналы стратегии молча отбрасываются, работает лишь половина диапазона.
- **BUG #2 — SFP для sell сломан.** `range_trading.py:77`: `if candle['low'] > resistance`
  вместо `high > resistance`. Пробой сопротивления вверх — это high, а не low.
  Условие практически всегда False.
- **BUG #3 — детектор диапазона всегда говорит «да».** `market_regime.py:385,392`:
  при отсутствии swing-уровней используется fallback `price*0.98 / *1.02` (±2%), который
  всегда шире `RANGE_MIN_WIDTH_PCT=0.5`. Диапазон «находится» в тренде и шуме.
  Плюс отклонения внутри `analyze()` не пишутся в БД как rejected (engine строки ~797–813),
  отсюда фиктивные «100% принятия».
- **BUG #4 — SL в шуме.** `calculate_range_plan`: `stop_loss = support - ATR*0.5`.
  При fake-поддержке вплотную к цене SL выходит ~0.19% — меньше одного бара ATR(5m),
  выбивается первым шумовым движением.
- **BUG #5 — путаный time-based exit.** Вложенная логика STALE/TIMEOUT в
  `monitor_paper_positions` (execution.py:529–546); позиции висят дольше декларированного.
- **BUG #6 — вход по рынку, а не у границы.** `range_trading.py:133,137`: `entry = price`,
  slippage съедает ход до mid-range.
- **Прочее:** `_realize_partial` считает PnL только для лонга; трейлинг только вверх;
  в REST OBI-фильтр работает на мусорных данных.

## Принятые решения (развилки с пользователем)

1. **Шорты** — полноценная поддержка side='buy'/'sell'.
2. **Режим** — проектируем под WebSocket (основной боевой). REST не ломаем: OBI-фильтр
   в REST делаем мягким/опциональным (реального стакана нет). Локально WebSocket
   запускается без препятствий (`websockets` установлен, режим = флаг `USE_WEBSOCKET`).
3. **Детектор диапазона** — строгий: нет реальных swing-high И swing-low → нет входа.
   Дополнительно требуем FLAT-режим рынка (через существующий `MarketRegimeDetector`).
4. **SL** — за реальным swing-уровнем, но не ближе `max(ATR*k, MIN_SL_PCT)` от входа.
5. **Вход** — у самой границы (лимитно, с небольшим отступом внутрь диапазона),
   а не по текущей рыночной цене.
6. **Выходы** — TP1 на mid-range (частичная фиксация) + перенос SL в безубыток;
   TP2 с отступом от противоположной границы. R:R считается **по TP1** (min 1.5),
   чтобы «награда» была достижимой, а не фиктивной.
7. **SFP** — починить математику для sell, оставить опциональным (`RANGE_USE_SFP`).
8. **Логирование** — писать rejected-сигналы в БД с причиной отклонения.

## Архитектура изменений

Работа затрагивает 4 модуля. Каждый юнит имеет чёткую границу.

### 1. `core/execution.py` — направленное исполнение (самый крупный кусок)

Ввести `side` во все методы работы с позицией. Позиция хранит `side` в dict.

- **`execute_trade`**: вычислять `risk_fraction` направленно —
  `buy: (entry - sl)/entry`, `sell: (sl - entry)/entry`. Передавать `side` из плана.
  `log_trade_open(side=...)` — брать реальный side (хранилище уже принимает параметр).
- **`monitor_paper_positions`**: направленные сравнения. Для buy TP срабатывает при
  `price >= tp`, SL при `price <= sl`; для sell — зеркально. Трейлинг: buy подтягивает
  вверх, sell — вниз. Безубыток и TP1/TP2 — с учётом стороны.
- **`_realize_partial`**: направленный PnL.
  `buy: (exit - entry_fill)*qty`, `sell: (entry_fill - exit)*qty`, минус комиссии.
- **`_finalize_position`**: направленный итоговый PnL и exit-fill (slippage в нужную сторону).

**Интерфейс:** позиция = dict с ключом `side`. Все внутренние сравнения инкапсулированы
в направленных хелперах (напр. `_is_tp_hit(pos, price)`, `_is_sl_hit(pos, price)`),
чтобы не размазывать `if side ==` по коду.

### 2. `strategies/market_regime.py` — строгий `has_clear_range`

- Убрать fallback `±2%`. Если нет swing-high выше цены ИЛИ swing-low ниже цены —
  вернуть `has_range=False`.
- Добавить проверку FLAT: диапазон валиден только если `detect_regime` вернул
  `trend_regime == 'FLAT'` (или через переданный `market_regime`, чтобы не дёргать API дважды).
- Оставить `width_pct >= RANGE_MIN_WIDTH_PCT` и `support < price < resistance`.

### 3. `strategies/range_trading.py` — вход, SFP, направление, план

- **SFP для sell** (`_check_swing_failure`): заменить `candle['low'] > resistance` на
  `candle['high'] > resistance`; текущая свеча закрывается ниже resistance.
- **Вход у границы**: `entry_price` = граница ± небольшой отступ внутрь диапазона
  (`RANGE_ENTRY_OFFSET_PCT`), а не `price`.
- **Прокинуть `side` в план** для execution.
- **OBI-фильтр**: в WebSocket-режиме читать OBI из `orderbook_manager` (сейчас игнорируется);
  в REST — делать фильтр мягким/пропускать при отсутствии данных.
- Вернуть `side` в возвращаемом контексте.

### 4. `core/risk_manager.py` — `calculate_range_plan` с минимумом SL и R:R по TP1

- **SL**: `buy: min(support - ATR*k, entry - max(ATR*k, entry*MIN_SL_PCT))` — то есть
  не ближе гарантированного минимума; зеркально для sell.
- **R:R по TP1**: проверять `reward_tp1/risk >= RANGE_MIN_RR`, а не по растянутому TP2.
- Убедиться, что все ветки (buy/sell, partial/full) возвращают согласованный `side`,
  `stop_loss`, `tp1`, `tp2`, `sl_after_tp1`.

### 5. `core/engine.py` — логирование rejected

- Когда `active_strategy.analyze()` вернул `None` — вызывать
  `storage.log_signal(decision="rejected", reason=...)` (сейчас пишется только в консоль).
- Стратегия должна возвращать причину отклонения (напр. dict `{result: None, reason: str}`
  или через отдельный канал), чтобы `/stats` был честным.

## Новые config-параметры

```python
RANGE_ENTRY_OFFSET_PCT = 0.05   # отступ входа внутрь диапазона от границы, %
RANGE_MIN_SL_PCT = 0.4          # минимальная дистанция SL от входа, %
RANGE_SL_ATR_MULT = 1.0         # множитель ATR для минимума SL
RANGE_REQUIRE_FLAT = True       # требовать FLAT-режим для входа
```

## Обработка ошибок

- Все fetch_ohlcv / orderbook в try/except с возвратом «нет сигнала» (как сейчас).
- Невалидный план (risk<=0, side неизвестен) → сигнал отклоняется, пишется rejected.
- Деление на ноль в R:R и risk_fraction — защищено guard-ами.

## Тестирование

Юнит-тесты (unittest.TestCase через pytest, как в `tests/`):

- `test_range_plan.py` — `calculate_range_plan` для buy и sell: SL за swing, минимум SL
  соблюдён, R:R по TP1 >= min, tp1/tp2/sl_after_tp1 с правильной стороны.
- `test_range_sfp.py` — `_check_swing_failure` для buy и sell на синтетических свечах
  (пробой + возврат = True; чистый тренд = False).
- `test_has_clear_range.py` — строгий детектор: нет swing → False; не FLAT → False;
  валидный флэт с двумя swing → True.
- `test_execution_side.py` — `execute_trade`/`monitor`/`_realize_partial` для sell:
  риск считается, TP/SL срабатывают зеркально, PnL шорта корректен.

## Что НЕ входит (YAGNI / отложено)

- Смена стратегии/выбора символов (вариант C) — отдельное обсуждение, если после фиксов
  сделок окажется слишком мало.
- Реальная торговля (real trading) — остаётся stub, только paper.
- Адаптивные пороги / self-learning (ROADMAP Фаза 3+).
