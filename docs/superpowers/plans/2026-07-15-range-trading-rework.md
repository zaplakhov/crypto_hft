# Range Trading Rework Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Починить и улучшить стратегию Range Trading так, чтобы она входила у границ реального флэт-диапазона, поддерживала шорты, ставила SL за структурой (не в шуме) и корректно фиксировала прибыль по TP1/TP2.

**Architecture:** Направление сделки (`side`) прокидывается через план → execution → мониторинг позиции. Детектор диапазона делается строгим (нет реальных swing → нет входа + требование FLAT). SL получает гарантированный минимум. Причина отклонения сигнала выставляется стратегией в атрибут и логируется engine в БД.

**Tech Stack:** Python 3, asyncio, pandas, ccxt, unittest (через pytest), colorama.

## Global Constraints

- Язык: код/идентификаторы — английский; комментарии и docstrings — по существующему стилю (русский в этом проекте допустим).
- `PAPER_TRADING` НЕ трогать (остаётся `True`). Реальная торговля — stub.
- Тесты: `unittest.TestCase`, запуск через `python -m pytest tests/`. Паттерн: `try/except` импорт pandas + `@unittest.skipIf(pd is None, ...)`, как в `tests/test_structural_levels.py`.
- Ruff: после Python-изменений прогнать `ruff check .` и `ruff format .`.
- ManualTA API: `ManualTA.calculate_rsi(series, period=14)`, `ManualTA.calculate_atr(df, period=14)`, `ManualTA.calculate_ema(series, span)` — возвращают pandas Series, брать `.iloc[-1]`.
- `env_flag(name, default)` и `os.getenv(...)` — паттерн объявления config-параметров.
- Комиссия/слиппедж: `config.TRADING_FEE_RATE`, `config.SLIPPAGE_PCT`.

---

### Task 1: Config-параметры для переработки

**Files:**
- Modify: `config.py` (после блока RANGE, ~строка 252)

**Interfaces:**
- Produces: `config.RANGE_ENTRY_OFFSET_PCT: float`, `config.RANGE_MIN_SL_PCT: float`, `config.RANGE_SL_ATR_MULT: float`, `config.RANGE_REQUIRE_FLAT: bool`

- [ ] **Step 1: Добавить параметры в config.py**

После строки `RANGE_MAX_HOLD_TIME = ...` (~252) добавить:

```python
# Range Trading Rework (2026-07)
RANGE_ENTRY_OFFSET_PCT = float(os.getenv("RANGE_ENTRY_OFFSET_PCT", "0.05"))  # отступ входа внутрь диапазона от границы, %
RANGE_MIN_SL_PCT = float(os.getenv("RANGE_MIN_SL_PCT", "0.4"))  # минимальная дистанция SL от входа, %
RANGE_SL_ATR_MULT = float(os.getenv("RANGE_SL_ATR_MULT", "1.0"))  # множитель ATR для минимума SL
RANGE_REQUIRE_FLAT = env_flag("RANGE_REQUIRE_FLAT", True)  # требовать FLAT-режим для входа
```

- [ ] **Step 2: Проверить импорт**

Run: `python -c "import config; print(config.RANGE_ENTRY_OFFSET_PCT, config.RANGE_MIN_SL_PCT, config.RANGE_SL_ATR_MULT, config.RANGE_REQUIRE_FLAT)"`
Expected: `0.05 0.4 1.0 True`

- [ ] **Step 3: Commit**

```bash
git add config.py
git commit -m "feat(config): add Range Trading rework parameters"
```

---

### Task 2: SL с гарантированным минимумом + R:R по TP1 (risk_manager)

**Files:**
- Modify: `core/risk_manager.py` — `calculate_range_plan` (строки 366–461)
- Test: `tests/test_range_plan.py` (create)

**Interfaces:**
- Consumes: `config.RANGE_MIN_SL_PCT`, `config.RANGE_SL_ATR_MULT`, `config.RANGE_MIN_RR`, `config.RANGE_USE_PARTIAL_TP`, `config.RANGE_TP1_SIZE`, `config.RANGE_TP2_DIST`
- Produces: `RiskManager.calculate_range_plan(price, support, resistance, atr, side) -> dict` с ключами: `stop_loss, take_profit, risk_pct, plan_mode='range', side, mid_range, range_width` и (если partial) `tp1, tp2, tp1_size, tp2_size, sl_after_tp1`. Гарантия: для buy `stop_loss <= price - max(atr*RANGE_SL_ATR_MULT, price*RANGE_MIN_SL_PCT/100)`; зеркально для sell.

- [ ] **Step 1: Написать падающий тест**

Create `tests/test_range_plan.py`:

```python
import unittest

try:
    import config
    from core.risk_manager import RiskManager
except Exception:  # pragma: no cover
    config = None
    RiskManager = None


@unittest.skipIf(RiskManager is None, "app modules not available")
class TestRangePlan(unittest.TestCase):
    def test_buy_sl_respects_min_distance(self):
        # support вплотную к цене; ATR маленький -> должен сработать min_sl_pct
        price = 100.0
        support = 99.95  # 0.05% ниже
        resistance = 101.0
        atr = 0.01  # крошечный ATR
        plan = RiskManager.calculate_range_plan(price, support, resistance, atr, side="buy")
        min_dist = price * config.RANGE_MIN_SL_PCT / 100.0
        self.assertLessEqual(plan["stop_loss"], price - min_dist + 1e-9)
        self.assertEqual(plan["side"], "buy")

    def test_sell_sl_above_entry(self):
        price = 100.0
        support = 99.0
        resistance = 100.05  # 0.05% выше
        atr = 0.01
        plan = RiskManager.calculate_range_plan(price, support, resistance, atr, side="sell")
        min_dist = price * config.RANGE_MIN_SL_PCT / 100.0
        self.assertGreaterEqual(plan["stop_loss"], price + min_dist - 1e-9)
        self.assertEqual(plan["side"], "sell")

    def test_rr_checked_on_tp1(self):
        price = 100.0
        support = 99.0
        resistance = 110.0
        atr = 0.5
        plan = RiskManager.calculate_range_plan(price, support, resistance, atr, side="buy")
        risk = abs(price - plan["stop_loss"])
        reward_tp1 = abs(plan["tp1"] - price)
        self.assertGreaterEqual(reward_tp1 / risk, config.RANGE_MIN_RR - 1e-6)
```

- [ ] **Step 2: Запустить тест — убедиться, что падает**

Run: `python -m pytest tests/test_range_plan.py -v`
Expected: FAIL (`side` отсутствует в плане / SL не соблюдает минимум)

- [ ] **Step 3: Переписать `calculate_range_plan`**

Заменить тело метода (строки 366–461) на:

```python
    @staticmethod
    def calculate_range_plan(price: float, support: float, resistance: float, atr: float, side: str) -> Dict:
        """
        Рассчитывает план для Range Trading с поддержкой TP1/TP2, безубытка и обеих сторон.
        SL ставится за границей, но не ближе max(ATR*mult, MIN_SL_PCT) от входа.
        R:R проверяется по TP1 (достижимая цель), а не по растянутому TP2.
        """
        range_width = resistance - support
        mid_range = (support + resistance) / 2

        sl_atr_mult = getattr(config, "RANGE_SL_ATR_MULT", 1.0)
        min_sl_pct = getattr(config, "RANGE_MIN_SL_PCT", 0.4)
        min_sl_dist = max(atr * sl_atr_mult, price * min_sl_pct / 100.0)

        if side == "buy":
            # SL за поддержкой, но не ближе гарантированного минимума
            structural_sl = support - atr * 0.5
            stop_loss = min(structural_sl, price - min_sl_dist)
            take_profit = resistance
        else:  # sell
            structural_sl = resistance + atr * 0.5
            stop_loss = max(structural_sl, price + min_sl_dist)
            take_profit = support

        risk = abs(price - stop_loss)
        if risk <= 0:
            risk = price * 0.02
            stop_loss = price - risk if side == "buy" else price + risk

        risk_pct = (risk / price) * 100 if price > 0 else 0.0

        plan = {
            "stop_loss": stop_loss,
            "take_profit": take_profit,
            "risk_pct": risk_pct,
            "plan_mode": "range",
            "side": side,
            "mid_range": mid_range,
            "range_width": range_width,
        }

        min_rr = getattr(config, "RANGE_MIN_RR", 1.5)

        if getattr(config, "RANGE_USE_PARTIAL_TP", True):
            tp1_size = getattr(config, "RANGE_TP1_SIZE", 0.5)
            tp2_dist = getattr(config, "RANGE_TP2_DIST", 0.95)

            tp1 = mid_range
            if side == "buy":
                tp2 = support + range_width * tp2_dist
            else:
                tp2 = resistance - range_width * tp2_dist

            # R:R по TP1: если TP1 не даёт нужный R:R — растягиваем именно TP1
            reward_tp1 = abs(tp1 - price)
            if risk > 0 and reward_tp1 / risk < min_rr:
                tp1 = price + risk * min_rr if side == "buy" else price - risk * min_rr

            fee_buffer = 0.001
            sl_after_tp1 = price * (1 + fee_buffer) if side == "buy" else price * (1 - fee_buffer)
            tp2_size = 1.0 - tp1_size

            plan.update({
                "tp1": tp1, "tp2": tp2, "tp1_size": tp1_size,
                "tp2_size": tp2_size, "sl_after_tp1": sl_after_tp1,
            })
        else:
            # Без partial: TP растягиваем до min_rr по основному TP
            reward = abs(take_profit - price)
            if risk > 0 and reward / risk < min_rr:
                take_profit = price + risk * min_rr if side == "buy" else price - risk * min_rr
                plan["take_profit"] = take_profit

        return plan
```

- [ ] **Step 4: Запустить тест — убедиться, что проходит**

Run: `python -m pytest tests/test_range_plan.py -v`
Expected: PASS (3 теста)

- [ ] **Step 5: Прогнать весь набор (регресс risk_manager)**

Run: `python -m pytest tests/ -q`
Expected: без новых падений

- [ ] **Step 6: Commit**

```bash
git add core/risk_manager.py tests/test_range_plan.py
git commit -m "feat(risk): directional range plan with SL floor and TP1-based R:R"
```

---

### Task 3: SFP-фикс для sell + вход у границы (range_trading)

**Files:**
- Modify: `strategies/range_trading.py` — `_check_swing_failure` (строки 33–86), `analyze` (строки 88–238)
- Test: `tests/test_range_sfp.py` (create)

**Interfaces:**
- Consumes: `config.RANGE_ENTRY_OFFSET_PCT`, план из Task 2 (`side` в результате)
- Produces: `RangeTradingStrategy._check_swing_failure(df, support, resistance, side, lookback)` — для sell использует `high > resistance`. `analyze(...)` возвращает контекст с ключами включая `side`; при отклонении выставляет `self.last_reject_reason: str` и возвращает `None`.

- [ ] **Step 1: Написать падающий тест SFP**

Create `tests/test_range_sfp.py`:

```python
import unittest

try:
    import pandas as pd
    from strategies.range_trading import RangeTradingStrategy
except Exception:  # pragma: no cover
    pd = None
    RangeTradingStrategy = None


@unittest.skipIf(pd is None or RangeTradingStrategy is None, "deps not available")
class TestRangeSFP(unittest.TestCase):
    def _strat(self):
        return RangeTradingStrategy(exchange=None, signal_processor=None)

    def _df(self, highs, lows, closes):
        n = len(highs)
        return pd.DataFrame({
            "time": list(range(n)),
            "open": closes, "high": highs, "low": lows,
            "close": closes, "volume": [1] * n,
        })

    def test_sell_sfp_detects_false_breakout_up(self):
        # свеча пробила resistance=100 вверх (high=101), затем вернулась и закрылась ниже
        support, resistance = 90.0, 100.0
        df = self._df(
            highs=[95, 101, 98, 97],
            lows=[93, 99, 96, 95],
            closes=[94, 99.5, 97, 96],  # текущая (последняя) close < resistance
        )
        self.assertTrue(self._strat()._check_swing_failure(df, support, resistance, "sell", lookback=3))

    def test_sell_no_sfp_in_clean_range(self):
        support, resistance = 90.0, 100.0
        df = self._df(
            highs=[95, 96, 97, 96],
            lows=[93, 94, 95, 94],
            closes=[94, 95, 96, 95],
        )
        self.assertFalse(self._strat()._check_swing_failure(df, support, resistance, "sell", lookback=3))

    def test_buy_sfp_detects_false_breakout_down(self):
        support, resistance = 90.0, 100.0
        df = self._df(
            highs=[95, 92, 94, 95],
            lows=[93, 89, 91, 92],  # вторая свеча пробила support вниз (low=89)
            closes=[94, 90.5, 93, 94],  # текущая close > support
        )
        self.assertTrue(self._strat()._check_swing_failure(df, support, resistance, "buy", lookback=3))
```

- [ ] **Step 2: Запустить тест — убедиться, что падает**

Run: `python -m pytest tests/test_range_sfp.py -v`
Expected: FAIL на `test_sell_sfp_detects_false_breakout_up` (сейчас sell проверяет `low > resistance`)

- [ ] **Step 3: Починить sell-ветку в `_check_swing_failure`**

В `strategies/range_trading.py` заменить блок sell (строки 71–84) на:

```python
        else:  # sell
            # Для sell: цена пробила resistance вверх (high > resistance),
            # затем вернулась и закрылась ниже resistance
            for i in range(len(recent_candles) - 1):
                candle = recent_candles.iloc[i]
                if candle['high'] > resistance:
                    for j in range(i + 1, len(recent_candles)):
                        if recent_candles.iloc[j]['close'] < resistance:
                            current_close = recent_candles.iloc[-1]['close']
                            if current_close < resistance:
                                return True
```

- [ ] **Step 4: Запустить тест — убедиться, что проходит**

Run: `python -m pytest tests/test_range_sfp.py -v`
Expected: PASS (3 теста)

- [ ] **Step 5: Вход у границы + reject_reason + side в analyze**

В `strategies/range_trading.py`:

(a) В `__init__` добавить в конце: `self.last_reject_reason = None`

(b) Заменить блок определения входа (строки 125–140) на:

```python
        # Определяем направление входа и цену входа у границы
        side = None
        entry_price = None
        offset_pct = getattr(config, 'RANGE_ENTRY_OFFSET_PCT', 0.05) / 100.0

        if distance_to_support <= entry_distance_pct:
            side = 'buy'
            # Вход чуть выше поддержки (внутрь диапазона)
            entry_price = support * (1 + offset_pct)
        elif distance_to_resistance <= entry_distance_pct:
            side = 'sell'
            # Вход чуть ниже сопротивления (внутрь диапазона)
            entry_price = resistance * (1 - offset_pct)
        else:
            self.last_reject_reason = "not_near_boundary"
            return None
```

(c) В вызов `plan = RiskManager.calculate_range_plan(...)` убедиться, что передаётся `side=side` (уже так). После расчёта плана в финальный `return {...}` (строки 217–232) добавить `'side': side,`.

(d) Во всех местах, где `analyze` делает `return None` по фильтру, перед ним выставлять `self.last_reject_reason`:
- нет диапазона (строка 116): `self.last_reject_reason = "no_range"`
- SFP не найден (после строки 158): `self.last_reject_reason = "no_sfp"`
- RSI buy (строка 172): `self.last_reject_reason = "rsi_not_oversold"`
- RSI sell (строка 174): `self.last_reject_reason = "rsi_not_overbought"`
- R:R (строка 194): `self.last_reject_reason = "low_rr"`
- спред (строка 205): `self.last_reject_reason = "spread"`
- OBI (строка 210): `self.last_reject_reason = "obi"`
- В начале успешной ветки (перед финальным `return {...}`): `self.last_reject_reason = None`

- [ ] **Step 6: Запустить весь набор**

Run: `python -m pytest tests/ -q`
Expected: без новых падений

- [ ] **Step 7: Commit**

```bash
git add strategies/range_trading.py tests/test_range_sfp.py
git commit -m "feat(range): fix sell SFP, enter at boundary, expose reject reason and side"
```

---

### Task 4: Строгий детектор диапазона (market_regime)

**Files:**
- Modify: `strategies/market_regime.py` — `has_clear_range` (строки 319–422)
- Modify: `strategies/range_trading.py` — вызов `has_clear_range`
- Test: `tests/test_has_clear_range.py` (create)

**Interfaces:**
- Consumes: `StructuralLevelsDetector.get_all_levels`, `config.RANGE_MIN_WIDTH_PCT`, `config.RANGE_REQUIRE_FLAT`
- Produces: `has_clear_range(symbol, exchange, lookback=None, min_width_pct=None, trend_regime=None)` возвращает `has_range=False`, если нет реального swing_high выше цены ИЛИ swing_low ниже цены (без ±2% fallback); если `RANGE_REQUIRE_FLAT` и `trend_regime` не 'FLAT' → `has_range=False`.

- [ ] **Step 1: Написать падающий тест**

Create `tests/test_has_clear_range.py`:

```python
import asyncio
import unittest

try:
    import pandas as pd
    from strategies.market_regime import MarketRegimeDetector
except Exception:  # pragma: no cover
    pd = None
    MarketRegimeDetector = None


class FakeExchange:
    def __init__(self, candles):
        self._candles = candles

    async def fetch_ohlcv(self, symbol, timeframe=None, limit=None):
        return self._candles


def _trending_candles(n=60):
    # монотонный рост -> нет swing_low ниже последней цены
    return [[i, 100 + i, 100 + i + 0.5, 100 + i - 0.5, 100 + i, 10] for i in range(n)]


def _range_candles(n=60):
    # пила между 100 и 104
    out = []
    for i in range(n):
        base = 100 if i % 6 < 3 else 104
        out.append([i, base, base + 0.5, base - 0.5, base, 10])
    return out


@unittest.skipIf(pd is None or MarketRegimeDetector is None, "deps not available")
class TestHasClearRange(unittest.TestCase):
    def test_trending_no_range(self):
        det = MarketRegimeDetector(exchange=None)
        ex = FakeExchange(_trending_candles())
        res = asyncio.run(det.has_clear_range("X/USDT:USDT", ex, trend_regime="TRENDING_UP"))
        self.assertFalse(res["has_range"])

    def test_not_flat_rejected(self):
        det = MarketRegimeDetector(exchange=None)
        ex = FakeExchange(_range_candles())
        res = asyncio.run(det.has_clear_range("X/USDT:USDT", ex, trend_regime="TRENDING_UP"))
        self.assertFalse(res["has_range"])
```

- [ ] **Step 2: Запустить тест — убедиться, что падает**

Run: `python -m pytest tests/test_has_clear_range.py -v`
Expected: FAIL (сейчас fallback ±2% делает `has_range=True`)

- [ ] **Step 3: Изменить сигнатуру `has_clear_range`**

Строки 319–320 заменить на:

```python
    async def has_clear_range(self, symbol: str, exchange, lookback: int = None,
                              min_width_pct: float = None,
                              trend_regime: str = None) -> Dict[str, Any]:
```

- [ ] **Step 4: Переписать блок support/resistance/has_range**

Заменить строки 380–398 на:

```python
            # Строгий отбор: нужны РЕАЛЬНЫЕ swing-уровни с обеих сторон, без ±2% fallback
            support_candidates = [low for low in swing_lows if low < current_price]
            resistance_candidates = [high for high in swing_highs if high > current_price]

            if not support_candidates or not resistance_candidates:
                return {
                    'has_range': False, 'support': 0.0, 'resistance': 0.0,
                    'width_pct': 0.0, 'current_price': float(current_price),
                    'distance_to_support_pct': 0.0, 'distance_to_resistance_pct': 0.0
                }

            support = max(support_candidates)
            resistance = min(resistance_candidates)

            width_pct = ((resistance - support) / current_price) * 100
            has_range = width_pct >= min_width_pct and support < current_price < resistance

            # Требование FLAT-режима
            import config as _cfg
            if getattr(_cfg, 'RANGE_REQUIRE_FLAT', True) and trend_regime is not None:
                if trend_regime != 'FLAT':
                    has_range = False

            distance_to_support_pct = ((current_price - support) / current_price) * 100
            distance_to_resistance_pct = ((resistance - current_price) / current_price) * 100

            return {
                'has_range': has_range,
                'support': float(support),
                'resistance': float(resistance),
                'width_pct': float(width_pct),
                'current_price': float(current_price),
                'distance_to_support_pct': float(distance_to_support_pct),
                'distance_to_resistance_pct': float(distance_to_resistance_pct)
            }
```

- [ ] **Step 5: Прокинуть `trend_regime` из стратегии**

В `strategies/range_trading.py`, вызов `has_clear_range` (строки 109–113), заменить на:

```python
        trend_regime = (market_regime or {}).get('trend_regime') if market_regime else None
        range_info = await self.regime_detector.has_clear_range(
            symbol, exchange,
            lookback=getattr(config, 'RANGE_LOOKBACK', 50),
            min_width_pct=getattr(config, 'RANGE_MIN_WIDTH_PCT', 0.5),
            trend_regime=trend_regime
        )
```

- [ ] **Step 6: Запустить тест — убедиться, что проходит**

Run: `python -m pytest tests/test_has_clear_range.py -v`
Expected: PASS (2 теста)

- [ ] **Step 7: Прогнать весь набор**

Run: `python -m pytest tests/ -q`
Expected: без новых падений

- [ ] **Step 8: Commit**

```bash
git add strategies/market_regime.py strategies/range_trading.py tests/test_has_clear_range.py
git commit -m "feat(regime): strict range detection, require real swings and FLAT"
```

---

### Task 5: Направленное исполнение позиции (execution) — buy + sell

**Files:**
- Modify: `core/execution.py` — `_realize_partial` (78–102), `execute_trade` (104–299), `_finalize_position` (319–421), `monitor_paper_positions` (423–546)
- Test: `tests/test_execution_side.py` (create)

**Interfaces:**
- Consumes: план с ключом `side` (Task 2), `config.SLIPPAGE_PCT`, `config.TRADING_FEE_RATE`, `config.RISK_PER_TRADE_PCT`, `config.POSITION_SIZE_PCT`, `config.MAX_TOTAL_RISK_PCT`, `config.MAX_OPEN_POSITIONS`
- Produces: позиция в `paper_positions[symbol]` содержит `side`; статические хелперы `ExecutionEngine._is_tp_hit(pos, price, tp) -> bool` и `ExecutionEngine._is_sl_hit(pos, price) -> bool` учитывают сторону; PnL шорта считается корректно.

- [ ] **Step 1: Написать падающий тест на шорт**

Create `tests/test_execution_side.py`:

```python
import asyncio
import unittest

try:
    import config
    from core.execution import ExecutionEngine
except Exception:  # pragma: no cover
    config = None
    ExecutionEngine = None


class FakeNotifier:
    async def send_alert(self, *a, **k):
        return None


class FakeStorage:
    def log_trade_open(self, **k):
        pass

    def log_trade_close(self, **k):
        pass


@unittest.skipIf(ExecutionEngine is None, "deps not available")
class TestExecutionSide(unittest.TestCase):
    def _engine(self):
        eng = ExecutionEngine(exchange=None, notifier=FakeNotifier(), storage=FakeStorage())
        eng.entry_optimizer = None  # отключаем pullback в тесте
        return eng

    def test_sell_position_opens(self):
        eng = self._engine()
        plan = {
            "side": "sell", "stop_loss": 101.0, "take_profit": 95.0,
            "risk_pct": 1.0, "plan_mode": "range",
        }
        ok = asyncio.run(eng.execute_trade("X/USDT:USDT", plan, current_price=100.0, strategy="range"))
        self.assertTrue(ok)
        pos = eng.paper_positions["X/USDT:USDT"]
        self.assertEqual(pos["side"], "sell")
        self.assertGreater(pos["risk_amount"], 0)

    def test_sell_sl_hit_detection(self):
        eng = self._engine()
        pos = {"side": "sell", "sl": 101.0, "entry": 100.0}
        self.assertTrue(eng._is_sl_hit(pos, 101.5))
        self.assertFalse(eng._is_sl_hit(pos, 100.5))

    def test_sell_tp_hit_detection(self):
        eng = self._engine()
        pos = {"side": "sell"}
        self.assertTrue(eng._is_tp_hit(pos, 94.0, 95.0))
        self.assertFalse(eng._is_tp_hit(pos, 96.0, 95.0))
```

- [ ] **Step 2: Запустить тест — убедиться, что падает**

Run: `python -m pytest tests/test_execution_side.py -v`
Expected: FAIL (`_is_sl_hit` не существует; sell даёт risk_fraction<=0 → False)

- [ ] **Step 3: Добавить направленные хелперы**

В `core/execution.py` в класс `ExecutionEngine` (после `_calc_equity`, ~строка 76) добавить:

```python
    @staticmethod
    def _is_sl_hit(pos, price):
        if pos.get('side') == 'sell':
            return price >= pos['sl']
        return price <= pos['sl']

    @staticmethod
    def _is_tp_hit(pos, price, tp):
        if tp is None:
            return False
        if pos.get('side') == 'sell':
            return price <= tp
        return price >= tp
```

- [ ] **Step 4: Направленный PnL в _realize_partial**

Заменить строки 87–92 на:

```python
        if pos.get('side') == 'sell':
            exit_fill = current_price * (1 + config.SLIPPAGE_PCT / 100)
        else:
            exit_fill = current_price * (1 - config.SLIPPAGE_PCT / 100)
        fee_rate = getattr(config, "TRADING_FEE_RATE", getattr(config, "TAKER_FEE_RATE", 0.0))
        entry_fill = pos.get('fill_entry', pos.get('entry'))
        if pos.get('side') == 'sell':
            gross = (entry_fill - exit_fill) * partial_qty
        else:
            gross = (exit_fill - entry_fill) * partial_qty
        fee_open = partial_stake * fee_rate
        fee_close = (partial_qty * exit_fill) * fee_rate
        pnl_amount = gross - fee_open - fee_close
```

- [ ] **Step 5: Направленный risk_fraction и side в execute_trade**

В `execute_trade`, заменить строки 165–169 на:

```python
            side = plan.get('side', 'buy')
            if side == 'sell':
                risk_fraction = (plan['stop_loss'] - entry_price) / entry_price
            else:
                risk_fraction = (entry_price - plan['stop_loss']) / entry_price
            if risk_fraction <= 0:
                if config.CONSOLE_LOG:
                    print(f"{Fore.YELLOW}⚠️ Невалидный SL для {side}{Style.RESET_ALL}")
                return False
```

В словарь `self.paper_positions[symbol]` (строки 214–235) добавить ключ `'side': side,`.

Заменить в вызове `log_trade_open` (строка 241) `side="buy"` на `side=side`.

- [ ] **Step 6: Направленный PnL в _finalize_position**

Заменить строки 327–333 на:

```python
        if pos.get('side') == 'sell':
            exit_fill = current_price * (1 + config.SLIPPAGE_PCT / 100)
            gross = (fill_entry - exit_fill) * qty
        else:
            exit_fill = current_price * (1 - config.SLIPPAGE_PCT / 100)
            gross = (exit_fill - fill_entry) * qty
        fee_rate = getattr(config, "TRADING_FEE_RATE", getattr(config, "TAKER_FEE_RATE", 0.0))
        fee_open = stake * fee_rate
        fee_close = (qty * exit_fill) * fee_rate
        pnl_amount = gross - fee_open - fee_close
        pnl_percent = (pnl_amount / stake * 100) if stake else 0.0
```

- [ ] **Step 7: Направленный трейлинг/безубыток в monitor_paper_positions**

Заменить строки 438–449 (блок трейлинга и безубытка) на:

```python
            side = pos.get('side', 'buy')
            if side == 'sell':
                pnl_pct_live = ((entry_price - current_price) / entry_price) * 100 if entry_price else 0.0

            if config.TRAIL_AFTER_PCT > 0:
                if side == 'sell':
                    pos['peak'] = min(pos.get('peak', pos['entry']), current_price)
                    peak_profit = ((pos['entry'] - pos['peak']) / pos['entry']) * 100
                    if peak_profit >= config.TRAIL_AFTER_PCT:
                        trail_stop = pos['peak'] * (1 + config.TRAIL_OFFSET_PCT / 100)
                        if trail_stop < pos['sl']:
                            pos['sl'] = trail_stop
                else:
                    pos['peak'] = max(pos.get('peak', pos['entry']), current_price)
                    peak_profit = ((pos['peak'] - pos['entry']) / pos['entry']) * 100
                    if peak_profit >= config.TRAIL_AFTER_PCT:
                        trail_stop = pos['peak'] * (1 - config.TRAIL_OFFSET_PCT / 100)
                        if trail_stop > pos['sl']:
                            pos['sl'] = trail_stop

            if config.BREAKEVEN_AFTER_PCT > 0 and pnl_pct_live >= config.BREAKEVEN_AFTER_PCT:
                if side == 'sell' and pos['sl'] > pos['entry']:
                    pos['sl'] = pos['entry']
                elif side == 'buy' and pos['sl'] < pos['entry']:
                    pos['sl'] = pos['entry']
```

(Строка 435, где `pnl_pct_live` считается для buy, остаётся выше этого блока; для sell перезаписывается первой строкой блока.)

- [ ] **Step 8: Направленные проверки TP/SL в monitor_paper_positions**

Заменить сравнения:
- строка 458: `if tp1 and not tp1_taken and self._is_tp_hit(pos, current_price, tp1):`
- строка 494: `if tp2 and not tp2_taken and self._is_tp_hit(pos, current_price, tp2):`
- строка 503 (старая partial): `if config.PARTIAL_TP_PCT > 0 and (not tp1) and (not pos.get('tp1_taken')) and pnl_pct_live >= config.PARTIAL_TP_PCT:` — оставить как есть (pnl_pct_live уже направленный).
- строка 514: `if main_tp and self._is_tp_hit(pos, current_price, main_tp):`
- строка 521: `elif self._is_sl_hit(pos, current_price):`

- [ ] **Step 9: Запустить тест — убедиться, что проходит**

Run: `python -m pytest tests/test_execution_side.py -v`
Expected: PASS (3 теста)

- [ ] **Step 10: Прогнать весь набор**

Run: `python -m pytest tests/ -q`
Expected: без новых падений (существующие long-тесты execution проходят)

- [ ] **Step 11: Commit**

```bash
git add core/execution.py tests/test_execution_side.py
git commit -m "feat(execution): directional buy/sell in open, monitor, partial, finalize"
```

---

### Task 6: Логирование rejected-сигналов в БД (engine)

**Files:**
- Modify: `core/engine.py` — WS None-ветка (~430–447) и REST None-ветка (~797–813)

**Interfaces:**
- Consumes: `active_strategy.last_reject_reason` (Task 3), `storage.log_signal(symbol, trigger, price, rsi, ob_ratio, spread, vol_delta, price_jump, decision, reason, ..., strategy)`
- Produces: при `context is None` и `active_strategy_name != 'spike'` вызывается `log_signal(decision="rejected", reason=<reason>)`.

- [ ] **Step 1: Добавить логирование в WS None-ветке**

В `core/engine.py`, в WS-ветке (блок «Сигнал не найден», после `self._strategy_log_counter[log_key] = counter + 1`) добавить:

```python
                            if active_strategy_name != 'spike':
                                reject_reason = getattr(active_strategy, 'last_reject_reason', None) or 'conditions_not_met'
                                self.storage.log_signal(
                                    symbol=symbol, trigger=f"{active_strategy_name.upper()}_REJECT",
                                    price=current_price, rsi=0, ob_ratio=0, spread=0,
                                    vol_delta=0, price_jump=0.0,
                                    decision="rejected", reason=reject_reason,
                                    strategy=active_strategy_name
                                )
```

- [ ] **Step 2: Добавить логирование в REST None-ветке**

Аналогично в REST-ветке (после `self._strategy_log_counter[log_key] = counter + 1`, ~строка 804) добавить тот же блок (`current_price` доступен в этом scope).

- [ ] **Step 3: Синтакс-проверка**

Run: `python -c "import ast; ast.parse(open('core/engine.py').read()); print('OK')"`
Expected: `OK`

- [ ] **Step 4: Прогнать весь набор**

Run: `python -m pytest tests/ -q`
Expected: без новых падений

- [ ] **Step 5: Commit**

```bash
git add core/engine.py
git commit -m "feat(engine): log rejected range signals to storage with reason"
```

---

### Task 7: Финальная проверка, ruff, документация

**Files:**
- Modify: `README.md` (блок Range Trading)

- [ ] **Step 1: Ruff lint + format**

Run: `ruff check . && ruff format .`
Expected: без ошибок (format может переформатировать — это ок)

- [ ] **Step 2: Полный прогон тестов**

Run: `python -m pytest tests/ -q`
Expected: все проходят

- [ ] **Step 3: Smoke-запуск (import + план sell)**

Run:
```bash
python -c "
import config
from strategies.range_trading import RangeTradingStrategy
s = RangeTradingStrategy(exchange=None, signal_processor=None)
print('reject_reason attr:', hasattr(s, 'last_reject_reason'))
from core.risk_manager import RiskManager
p = RiskManager.calculate_range_plan(100, 99, 101, 0.3, 'sell')
print('sell plan side:', p['side'], 'sl>entry:', p['stop_loss'] > 100)
"
```
Expected: `reject_reason attr: True`, `sell plan side: sell sl>entry: True`

- [ ] **Step 4: Обновить README (Range Trading блок)**

Добавить в раздел Range Trading пометку: поддержка шортов (sell у сопротивления), строгий детектор диапазона (требует реальные swing + FLAT), SL с гарантированным минимумом (`RANGE_MIN_SL_PCT`, `RANGE_SL_ATR_MULT`), вход у границы (`RANGE_ENTRY_OFFSET_PCT`), логирование rejected-сигналов.

- [ ] **Step 5: Commit**

```bash
git add README.md config.py core/ strategies/
git commit -m "docs: document Range Trading rework (shorts, strict range, SL floor)"
```

---

## Self-Review (выполнено при написании)

- **Покрытие спеки:** BUG#1→Task5, BUG#2→Task3, BUG#3→Task4+Task6, BUG#4→Task2, BUG#5→(упрощение таймаута оставлено вне скоупа, см. примечание), BUG#6→Task3. Шорты→Task5. Строгий детектор→Task4. SL floor→Task2. Вход у границы→Task3. TP1 R:R→Task2. SFP→Task3. Логирование→Task6. Config→Task1.
- **Примечание по BUG#5:** запутанный time-based exit не переписывается отдельной задачей — он остаётся функциональным. Упрощение выделяется в отдельный follow-up, чтобы не раздувать Task5. Осознанное сужение скоупа.
- **Placeholder scan:** нет TODO/TBD; весь код приведён целиком.
- **Type consistency:** план возвращает `side` (Task2) → читается в execution (Task5) и range_trading (Task3); `last_reject_reason` (Task3) → читается engine (Task6); `_is_tp_hit(pos, price, tp)` / `_is_sl_hit(pos, price)` (Task5) — единая сигнатура во всех вызовах.
