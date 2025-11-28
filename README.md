# 🦁 Crypro HFT

Асинхронный высокочастотный торговый бот для криптовалютных рынков с поддержкой REST и WebSocket режимов.

## 📋 Описание

Crypro HFT — это HFT скальпер для USDT-перпетуалов Bybit, который отслеживает всплески объёма и цены в реальном времени. Бот использует микроструктурный анализ рынка, фильтрует сигналы по множеству критериев и выполняет paper-trading с полным управлением рисками.

### Ключевые особенности

- **Гибридная архитектура**: Поддержка REST (v16) и WebSocket (v17) режимов
- **Низкая задержка**: WebSocket режим снижает задержку получения данных с 2000 мс до 20-50 мс
- **Volume Spike Detector**: Z-Score анализ всплесков объёма в реальном времени
- **Кластеризация всплесков**: Фильтрация одиночных всплесков, требование кластеров или улучшения OBI
- **Мультистратегийный режим (Phase 3)**: Поддержка нескольких стратегий для разных режимов рынка
  - **Spike Strategy**: Торговля на всплесках объема (основная стратегия)
  - **Range Trading (v17.2+)**: Торговля в диапазоне с улучшениями:
    - Частичная фиксация (TP1 на Mid-Range, TP2 с отступом от границы)
    - Безубыток после TP1
    - SFP (Swing Failure Pattern) для входа после ложного пробоя
    - Time-based exit для освобождения капитала
  - **Mean Reversion**: Откат к среднему значению при сильных отклонениях
  - **Micro-Trend**: Следование микро-трендам на малых таймфреймах
- **Определение режима рынка (Phase 1)**: Автоматическое определение тренда/флэта и волатильности
- **Мульти-таймфреймный анализ (Phase 1)**: Проверка тренда на нескольких таймфреймах (1h, 4h, 1d)
- **Адаптивные фильтры (Phase 1)**: Пороги RSI, OBI и ATR автоматически адаптируются к режиму рынка
- **Микроструктурный анализ**: Order Book Imbalance (OBI), спред, глубина стакана
- **Оптимизация входа (Phase 2)**: Ожидание pullback к EMA на младших ТФ, оценка качества входа и динамический размер позиции
- **Структурный TP/SL (Phase 2)**: Расчет целей и стопов по swing-high/low и уровням объема, гибридный режим с ATR
- **Многоступенчатый выход (Phase 2)**: TP1/TP2 с разными долями фиксации и автоматическим поднятием SL после TP1
- **Управление рисками**: ATR-based SL/TP, трейлинг-стоп, безубыток, частичная фиксация
- **Telegram интеграция**: Полное управление и уведомления через Telegram бота, включая переключение стратегий
- **Гибкое хранение**: SQLite или PostgreSQL для сигналов, сделок и логов

## 🏗️ Архитектура

```
crypto_hft/
├── main.py              # Точка входа
├── config.py            # Конфигурация (пороги, режимы)
├── storage.py           # SQLite хранилище
├── storage_pg.py        # PostgreSQL хранилище
│
├── core/                # Основной движок
│   ├── engine.py        # Главный event loop (REST/WebSocket)
│   ├── execution.py     # Исполнение ордеров (paper/real)
│   ├── risk_manager.py  # Управление рисками
│   └── logger.py        # Логирование
│
├── data/                # Работа с данными
│   ├── feed.py          # WebSocket клиент (Bybit)
│   ├── sliding_window.py # Sliding window для объёмов
│   └── orderbook.py     # Локальный стакан и OBI
│
├── strategies/          # Торговые стратегии
│   ├── base_strategy.py      # Базовый класс для всех стратегий
│   ├── strategy_router.py    # Маршрутизатор стратегий
│   ├── spike_strategy.py     # Spike стратегия (всплески объема)
│   ├── range_trading.py      # Range Trading стратегия (Phase 3)
│   ├── mean_reversion.py     # Mean Reversion стратегия (Phase 3)
│   ├── micro_trend.py        # Micro-Trend стратегия (Phase 3)
│   ├── volume_spike.py       # Z-Score детектор всплесков + кластеризация
│   ├── signals.py            # Логика принятия решений
│   ├── analyzer.py            # Технический анализ (RSI, ATR, EMA) + мульти-ТФ
│   ├── market_regime.py      # Определение режима рынка (Phase 1)
│   ├── structural_levels.py  # Определение структурных уровней (Phase 2)
│   └── entry_optimizer.py    # Оптимизация входа (Phase 2)
│
├── telegram/            # Telegram бот
│   └── bot_service.py    # Уведомления и управление
│
├── tools/               # Утилиты
│   ├── backtest.py      # Бэктестинг стратегий
│   ├── export_db.py     # Экспорт данных из БД
│   ├── fetch_history.py # Загрузка исторических данных
│   └── list_symbols.py  # Список доступных символов
│
└── tests/               # Тесты
    ├── test_execution.py
    ├── test_ta.py
    ├── test_market_regime.py
    ├── test_volume_cluster.py
    └── test_mtf_filters.py
```

## 🚀 Быстрый старт

### 1. Установка зависимостей

```bash
python3 -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Настройка окружения

Создайте файл `.env` в корне проекта:

```env
# Telegram
TG_BOT_TOKEN=your_telegram_bot_token
TG_CHAT_ID=your_telegram_chat_id

# Bybit API (Mainnet)
BYBIT_MAINNET_API_KEY=your_api_key
BYBIT_MAINNET_SECRET=your_api_secret

# Bybit API (Testnet) - опционально
BYBIT_TESTNET_API_KEY=your_testnet_api_key
BYBIT_TESTNET_API_SECRET=your_testnet_api_secret

# PostgreSQL (опционально)
USE_POSTGRES=0  # 1 для использования PostgreSQL
PG_DSN=postgres://user:pass@host:port/db
# или отдельные параметры:
# PG_HOST=localhost
# PG_PORT=5432
# PG_DATABASE=crypto_hft
# PG_USER=user
# PG_PASSWORD=password
# PG_SSLMODE=prefer

# Дополнительные опции
USE_WEBSOCKET=0  # 1 для WebSocket режима (v17)
RESET_STATS_ON_START=0  # 1 для очистки статистики при запуске

# Авторанжирование символов (требует USE_WEBSOCKET=1)
AUTO_RANK_SYMBOLS=0  # 1 для включения авторанжирования
AUTO_RANK_INTERVAL_MINUTES=30  # Интервал обновления (минуты)
AUTO_RANK_TOP_N=20  # Количество топовых символов
AUTO_RANK_MIN_VOLUME_USDT=1000000  # Минимальный объем ($)

# Market Regime Detection (Phase 1)
MARKET_REGIME_ENABLED=1  # Включить определение режима рынка
TREND_RSI_LIMIT_LOOSE=75  # RSI лимит для сильного тренда
FLAT_RSI_LIMIT_STRICT=65  # RSI лимит для флэта
HIGH_VOL_ATR_MULTIPLIER=3.0  # ATR multiplier для высокой волатильности
LOW_VOL_ATR_MULTIPLIER=2.0  # ATR multiplier для низкой волатильности

# Multi-Timeframe Filters (Phase 1)
CHECK_DAILY_TREND=1  # Проверять дневной тренд
CHECK_4H_TREND=1  # Проверять 4h тренд
REJECT_AGAINST_DAILY_TREND=1  # Отклонять сигналы против дневного тренда
MTF_CACHE_TTL_SECONDS=30  # TTL кеша мульти-ТФ данных (секунды)

# Volume Spike Clustering (Phase 1)
SPIKE_CLUSTER_ENABLED=1  # Включить кластеризацию всплесков
SPIKE_CLUSTER_MIN_SPIKES=2  # Минимум всплесков для кластера
SPIKE_CLUSTER_WINDOW_SECONDS=300  # Окно кластеризации (секунды, 5 минут)
SPIKE_WITH_OBI_IMPROVEMENT_ENABLED=1  # Разрешить одиночный всплеск при улучшении OBI

# Multi-Strategy Mode (Phase 3)
ACTIVE_STRATEGY=spike  # 'spike', 'range', 'mean_reversion', 'micro_trend'

# Range Trading Strategy
RANGE_TRADING_ENABLED=1  # Включить Range Trading
RANGE_LOOKBACK=50  # Количество свечей для определения диапазона
RANGE_MIN_WIDTH_PCT=0.5  # Минимальная ширина диапазона в %
RANGE_ENTRY_DISTANCE_PCT=0.1  # Расстояние от границы для входа в %
RANGE_MIN_RR=1.5  # Минимальный R:R для Range Trading

# Range Trading Improvements (v17.2+)
RANGE_USE_PARTIAL_TP=1  # Включить частичную фиксацию (TP1/TP2)
RANGE_TP1_PCT=0.5  # TP1 на 50% ширины канала (Mid-Range)
RANGE_TP1_SIZE=0.5  # Закрыть 50% объема на TP1
RANGE_TP2_DIST=0.95  # TP2 на 95% ширины (отступ от границы)

RANGE_USE_SFP=1  # Ждать ложного пробоя перед входом (Swing Failure Pattern)
RANGE_SFP_LOOKBACK=3  # Сколько свечей ждать возврата цены

RANGE_MAX_HOLD_TIME=30  # Минут до принудительного закрытия (Time-based exit)

# Mean Reversion Strategy
MEAN_REVERSION_ENABLED=1  # Включить Mean Reversion
MEAN_REVERSION_LOOKBACK=20  # Количество свечей для расчета среднего
MEAN_REVERSION_DEVIATION=2.0  # Стандартных отклонений для входа
MEAN_REVERSION_MIN_RR=1.2  # Минимальный R:R для Mean Reversion
MEAN_REVERSION_MAX_RSI=75  # Максимальный RSI для входа (перекупленность)
MEAN_REVERSION_MIN_RSI=25  # Минимальный RSI для входа (перепроданность)
MEAN_REVERSION_ATR_MULTIPLIER=1.5  # Множитель ATR для SL

# Micro-Trend Strategy
MICRO_TREND_ENABLED=1  # Включить Micro-Trend
MICRO_TREND_TIMEFRAME=1m  # Таймфрейм для микро-трендов
MICRO_TREND_EMA_FAST=9  # Период быстрой EMA
MICRO_TREND_EMA_SLOW=21  # Период медленной EMA
MICRO_TREND_MIN_VOLUME_RATIO=1.2  # Объем выше среднего (коэффициент)
MICRO_TREND_ATR_MULTIPLIER=1.5  # Множитель ATR для TP/SL
```

### 3. Конфигурация

Отредактируйте `config.py` для настройки параметров торговли:

```python
# Режимы работы
TESTNET_MODE = False      # False = Mainnet
PAPER_TRADING = True      # True = Paper trading (виртуальные сделки)
CONSOLE_LOG = True        # True = Подробные логи в консоли
USE_WEBSOCKET = False     # True = WebSocket режим (v17)

# Пороги триггеров
MIN_24H_VOLUME = 5_000_000      # Минимальный 24ч объём ($)
SPIKE_THRESHOLD_USDT = 15_000   # Порог всплеска объёма ($)
PRICE_JUMP_PERCENT = 0.6        # Порог скачка цены (%)

# Фильтры
CHECK_TREND = True        # Проверка тренда (EMA200)
CHECK_RSI = True          # Проверка RSI
CHECK_SPREAD = True       # Проверка спреда
CHECK_ORDERBOOK = True    # Проверка дисбаланса стакана
CHECK_PUMP = True         # Защита от пампов
CHECK_SUPPLY = False      # Проверка инфляции токена (CoinGecko)

# Пороги фильтров
RSI_LIMIT = 70            # Максимальный RSI (базовый)
MAX_PUMP_PERCENT = 30.0   # Максимальный рост цены (%)
MAX_SPREAD_PERCENT = 0.5  # Максимальный спред (%)
IMBALANCE_THRESHOLD = 1.1 # Минимальный дисбаланс стакана

# Управление рисками
ATR_MULTIPLIER = 2.5      # Множитель ATR для SL/TP (базовый)
RISK_PER_TRADE_PCT = 0.01 # Риск на сделку (1% от equity)
MAX_TOTAL_RISK_PCT = 0.1  # Максимальный суммарный риск (10%)
POSITION_SIZE_PCT = 0.05  # Размер позиции (5% от equity)

# Трейлинг и управление позициями
TRAIL_AFTER_PCT = 1.5     # Включить трейлинг после прибыли (%)
TRAIL_OFFSET_PCT = 0.5    # Отступ трейлинга (%)
BREAKEVEN_AFTER_PCT = 0.8 # Безубыток после прибыли (%)
PARTIAL_TP_PCT = 1.0      # Частичная фиксация при прибыли (%)
PARTIAL_TP_SIZE = 0.5     # Размер частичной фиксации (50%)
TIMEOUT_MINUTES = 45      # Тайм-аут позиции (минуты)

# WebSocket параметры (v17)
WEBSOCKET_SYMBOLS = ['BTC/USDT:USDT', 'ETH/USDT:USDT']  # Символы для подписки (используется только если AUTO_RANK_SYMBOLS=False)
SLIDING_WINDOW_SECONDS = 60   # Размер окна для объёмов (сек)
ZSCORE_WINDOW_SECONDS = 300   # Размер окна для Z-Score (сек)
ZSCORE_THRESHOLD = 3.0        # Порог Z-Score для сигнала

# Автоматическое ранжирование символов (v17.1)
AUTO_RANK_SYMBOLS = False     # Включить авторанжирование символов
AUTO_RANK_INTERVAL_MINUTES = 30  # Интервал обновления ранга (минуты)
AUTO_RANK_TOP_N = 20         # Количество топовых символов для подписки
AUTO_RANK_MIN_VOLUME_USDT = 1000000  # Минимальный 24h объем для включения ($)

# Мультистратегийный режим (Phase 3)
ACTIVE_STRATEGY = 'spike'  # 'spike', 'range', 'mean_reversion', 'micro_trend'

# Range Trading Strategy
RANGE_TRADING_ENABLED = True
RANGE_LOOKBACK = 50
RANGE_MIN_WIDTH_PCT = 0.5
RANGE_ENTRY_DISTANCE_PCT = 0.1
RANGE_MIN_RR = 1.5

# Range Trading Improvements (v17.2+)
RANGE_USE_PARTIAL_TP = True  # Включить частичную фиксацию (TP1/TP2)
RANGE_TP1_PCT = 0.5  # TP1 на 50% ширины канала (Mid-Range)
RANGE_TP1_SIZE = 0.5  # Закрыть 50% объема на TP1
RANGE_TP2_DIST = 0.95  # TP2 на 95% ширины (отступ от границы)

RANGE_USE_SFP = True  # Ждать ложного пробоя перед входом (Swing Failure Pattern)
RANGE_SFP_LOOKBACK = 3  # Сколько свечей ждать возврата цены

RANGE_MAX_HOLD_TIME = 30  # Минут до принудительного закрытия (Time-based exit)

# Mean Reversion Strategy
MEAN_REVERSION_ENABLED = True
MEAN_REVERSION_LOOKBACK = 20
MEAN_REVERSION_DEVIATION = 2.0
MEAN_REVERSION_MIN_RR = 1.2
MEAN_REVERSION_MAX_RSI = 75
MEAN_REVERSION_MIN_RSI = 25
MEAN_REVERSION_ATR_MULTIPLIER = 1.5

# Micro-Trend Strategy
MICRO_TREND_ENABLED = True
MICRO_TREND_TIMEFRAME = '1m'
MICRO_TREND_EMA_FAST = 9
MICRO_TREND_EMA_SLOW = 21
MICRO_TREND_MIN_VOLUME_RATIO = 1.2
MICRO_TREND_ATR_MULTIPLIER = 1.5
```

### 4. Запуск

```bash
python main.py
```

## 📡 Режимы работы

### REST режим (v16 совместимость)

Классический режим с REST polling каждые 2 секунды:

```bash
# В config.py или через env
USE_WEBSOCKET = False
```

**Особенности:**
- Задержка получения данных: ~2000 мс
- Совместимость с v16
- Стабильная работа без дополнительных зависимостей

### WebSocket режим (v17)

Режим реального времени с WebSocket подключением:

```bash
# В config.py или через env
USE_WEBSOCKET = True
```

**Особенности:**
- Задержка получения данных: 20-50 мс
- Z-Score анализ всплесков объёма
- Order Book Imbalance в реальном времени
- Sliding window для расчёта объёмов
- **Кластеризация всплесков**: фильтрация одиночных всплесков
- **Авторанжирование символов**: автоматический выбор лучших символов для торговли

**Требования:**
- Установленный `websockets`: `pip install websockets`

#### Авторанжирование символов (v17.1)

Бот может автоматически выбирать лучшие символы для торговли на основе реальных метрик WebSocket:

**Как работает:**
1. При запуске получает начальный список топовых символов с биржи (по объёму)
2. Каждые N минут ранжирует все активные символы по:
   - **Объём** (real-time из sliding window)
   - **Z-Score** (частота и сила всплесков)
   - **Количество всплесков** (активность символа)
   - **Спред** (ликвидность стакана)
3. Автоматически подписывается на топ-N символов
4. Отписывается от низкоранговых символов

**Включение:**

```python
# В config.py
AUTO_RANK_SYMBOLS = True
AUTO_RANK_INTERVAL_MINUTES = 30  # Обновление каждые 30 минут
AUTO_RANK_TOP_N = 20             # Топ-20 символов
AUTO_RANK_MIN_VOLUME_USDT = 1000000  # Минимум $1M объем
```

Или через переменные окружения:

```env
AUTO_RANK_SYMBOLS=1
AUTO_RANK_INTERVAL_MINUTES=30
AUTO_RANK_TOP_N=20
AUTO_RANK_MIN_VOLUME_USDT=1000000
```

**Преимущества:**
- Автоматически фокусируется на самых активных и ликвидных символах
- Адаптируется к изменениям рынка
- Не требует ручного обновления списка символов
- Использует реальные метрики из WebSocket, а не исторические данные

## 📖 Пользовательский мануал

### Общая идея и режимы работы

Crypro HFT — это **HFT-скальпер для USDT-перпетуалов Bybit**, который:
- получает рыночные данные:
  - либо через **REST** (старый режим v16),
  - либо через **WebSocket** (новый режим v17, низкая задержка);
- поддерживает **несколько торговых стратегий** для разных режимов рынка (Phase 3);
- **детектит всплески объёма (Volume Spike)** по Z-Score (основная стратегия);
- проверяет **микроструктуру рынка** (стакан, спред, дисбаланс, пампы и т.д.);
- определяет **режим рынка** (тренд/флэт, волатильность) и адаптирует фильтры;
- использует **мульти-таймфреймный анализ** для проверки тренда;
- применяет **кластеризацию всплесков** для фильтрации ложных сигналов;
- при одобрении сигнала **открывает бумажную позицию (paper trading)** и далее управляет ею (SL/TP, трейлинг, безубыток, частичная фиксация);
- всё это логируется в базу и отображается в **Telegram**.

**Рекомендуемый боевой режим:** WebSocket + PAPER_TRADING = True.

### Торговые стратегии (Phase 3)

Бот поддерживает несколько стратегий для работы в разных режимах рынка:

#### 1. Spike Strategy (основная)
**Когда использовать:** При наличии сильных всплесков объема и кластеров всплесков.

**Как работает:**
- Обнаруживает всплески объема через Z-Score анализ
- Требует кластеры всплесков или улучшение OBI
- Использует строгие фильтры (тренд, RSI, стакан)

**Параметры:** Использует стандартные параметры из конфига (SPIKE_THRESHOLD_USDT, ZSCORE_THRESHOLD и т.д.)

#### 2. Range Trading
**Когда использовать:** Когда рынок находится во флэте с четкими уровнями поддержки и сопротивления.

**Как работает:**
- Определяет диапазон через swing highs/lows и структурные уровни
- **SFP (Swing Failure Pattern)**: Ждет ложного пробоя границы перед входом (собирает стопы, затем возвращается)
- Вход у границ диапазона (поддержка/сопротивление) после подтверждения SFP
- **Частичная фиксация**: TP1 на середине диапазона (Mid-Range), TP2 с отступом от противоположной границы
- **Безубыток**: После срабатывания TP1, SL перемещается в точку входа
- **Time-based exit**: Закрывает позицию принудительно, если через N минут цена не достигла TP1 и PnL близок к нулю
- Проверяет минимальную ширину диапазона и R:R

**Базовые параметры:**
- `RANGE_LOOKBACK=50` - количество свечей для определения диапазона
- `RANGE_MIN_WIDTH_PCT=0.5` - минимальная ширина диапазона в %
- `RANGE_ENTRY_DISTANCE_PCT=0.1` - расстояние от границы для входа в %
- `RANGE_MIN_RR=1.5` - минимальный R:R

**Улучшения (v17.2+):**
- `RANGE_USE_PARTIAL_TP=True` - включить частичную фиксацию (TP1/TP2)
- `RANGE_TP1_PCT=0.5` - TP1 на 50% ширины канала (Mid-Range)
- `RANGE_TP1_SIZE=0.5` - закрыть 50% объема на TP1
- `RANGE_TP2_DIST=0.95` - TP2 на 95% ширины (отступ от границы для опережения лимитных ордеров)
- `RANGE_USE_SFP=True` - ждать ложного пробоя перед входом (Swing Failure Pattern)
- `RANGE_SFP_LOOKBACK=3` - сколько свечей ждать возврата цены после пробоя
- `RANGE_MAX_HOLD_TIME=30` - минут до принудительного закрытия (если PnL близок к нулю)

**Логика работы:**
1. **SFP Detection**: Если `RANGE_USE_SFP=True`, стратегия ждет, пока цена пробьет границу диапазона (соберет стопы), а затем вернется и закроется внутри диапазона. Это сигнал о том, что пробой был ложным.
2. **Entry**: Вход происходит после подтверждения SFP (или сразу при касании границы, если SFP отключен).
3. **TP1 (Mid-Range)**: При достижении середины диапазона закрывается 50% позиции, SL перемещается в безубыток.
4. **TP2 (95% диапазона)**: Оставшиеся 50% закрываются не на самой границе, а с отступом (95%), чтобы опередить лимитные ордера толпы.
5. **Time-based Exit**: Если через `RANGE_MAX_HOLD_TIME` минут цена не достигла TP1 и PnL близок к нулю (< 0.5%), позиция закрывается принудительно для освобождения капитала.

#### 3. Mean Reversion
**Когда использовать:** Когда цена сильно отклоняется от среднего значения (EMA) и ожидается откат.

**Как работает:**
- Рассчитывает EMA и стандартное отклонение за N свечей
- Вход при отклонении цены от EMA на ≥X стандартных отклонений
- Направление: buy если цена ниже EMA, sell если выше
- Проверка RSI для подтверждения (перекупленность/перепроданность)
- TP: возврат к EMA, SL: на основе ATR

**Параметры:**
- `MEAN_REVERSION_LOOKBACK=20` - количество свечей для расчета среднего
- `MEAN_REVERSION_DEVIATION=2.0` - стандартных отклонений для входа
- `MEAN_REVERSION_MIN_RR=1.2` - минимальный R:R
- `MEAN_REVERSION_MAX_RSI=75` - максимальный RSI для входа
- `MEAN_REVERSION_MIN_RSI=25` - минимальный RSI для входа
- `MEAN_REVERSION_ATR_MULTIPLIER=1.5` - множитель ATR для SL

#### 4. Micro-Trend
**Когда использовать:** При низкой волатильности и наличии коротких трендов на малых таймфреймах.

**Как работает:**
- Использует быструю и медленную EMA на малом таймфрейме (1m или 5m)
- Вход при пересечении EMA (золотой крест / смертельный крест)
- Подтверждение объемом (объем выше среднего)
- Короткие TP/SL на основе ATR (меньший множитель)

**Параметры:**
- `MICRO_TREND_TIMEFRAME=1m` - таймфрейм для микро-трендов
- `MICRO_TREND_EMA_FAST=9` - период быстрой EMA
- `MICRO_TREND_EMA_SLOW=21` - период медленной EMA
- `MICRO_TREND_MIN_VOLUME_RATIO=1.2` - объем выше среднего (коэффициент)
- `MICRO_TREND_ATR_MULTIPLIER=1.5` - множитель ATR для TP/SL

#### Переключение стратегий

**Через конфиг:**
```python
# В config.py
ACTIVE_STRATEGY = 'range'  # или 'spike', 'mean_reversion', 'micro_trend'
```

**Через переменную окружения:**
```env
ACTIVE_STRATEGY=range
```

**Через Telegram:**
```
/strategy range
```

**Включение/выключение стратегий:**
```python
# В config.py
RANGE_TRADING_ENABLED = True
MEAN_REVERSION_ENABLED = True
MICRO_TREND_ENABLED = True
```

### Что именно делает стратегия

#### Выбор стратегии

Бот использует **Strategy Router** для выбора активной стратегии:
- По умолчанию используется **Spike Strategy** (основная стратегия на всплесках объема)
- Можно переключить на другую стратегию через конфиг (`ACTIVE_STRATEGY`) или Telegram команду `/strategy`
- Каждая стратегия имеет свои условия входа и фильтры
- Все стратегии используют общий `ExecutionEngine` и систему управления рисками

**Рекомендации по выбору стратегии:**
- **Spike**: Используйте когда есть сильные всплески объема (обычно в активные периоды рынка)
- **Range Trading**: Используйте во флэте, когда цена движется в четком диапазоне
- **Mean Reversion**: Используйте когда цена сильно отклоняется от среднего и ожидается откат
- **Micro-Trend**: Используйте при низкой волатильности для ловли коротких трендов

#### Источник данных

**WebSocket-режим:**
- `data/feed.py` (`BybitWebsocketClient`) получает:
  - `publicTrade.*` — реальные сделки,
  - `orderbook.50.*` — стакан 50х50.
- Каждая сделка попадает в `MultiSymbolSlidingWindow`:
  - хранит `(timestamp, volume, price)` в `deque` для каждого символа;
  - быстро считает объём за последние `SLIDING_WINDOW_SECONDS` секунд.
- Обновления стакана уходят в `OrderBookManager`:
  - поддерживается локальный стакан;
  - считаются спред и OBI.

**REST-режим:**
- `ccxt.fetch_tickers()` каждые `POLL_INTERVAL` секунд.
- Используются агрегированные поля (`last`, `quoteVolume`, `percentage` и т.д.).

#### Volume Spike Detector (всплески объёма)

Файл: `strategies/volume_spike.py` (`VolumeSpikeDetector`).

Для каждого символа:
1. Берётся **агрегированный объём за окно** `SLIDING_WINDOW_SECONDS` (например, 60 сек).
2. Ведётся история объёмов за `ZSCORE_WINDOW_SECONDS` (например, 300 сек).
3. Считается **Z-Score**:
   - Z = (current_volume - mean) / std,
   - используется минимум 10 точек в истории.
4. Если `Z > ZSCORE_THRESHOLD` (по умолчанию 3.0) — считаем это **аномальным всплеском объёма**.

**Кластеризация всплесков (Phase 1):**
- Ведётся история временных меток всплесков для каждого символа.
- Сигнал разрешается только если:
  - Есть **кластер всплесков** (≥2 всплеска за `SPIKE_CLUSTER_WINDOW_SECONDS`), ИЛИ
  - Одиночный всплеск + **улучшение OBI** (если `SPIKE_WITH_OBI_IMPROVEMENT_ENABLED = True`).
- Это помогает отфильтровать ложные сигналы от одиночных всплесков.

#### Определение режима рынка (Phase 1)

Файл: `strategies/market_regime.py` (`MarketRegimeDetector`).

Бот автоматически определяет режим рынка на основе:
- **Тренд**: анализ EMA200 и структуры цены (higher highs/lower lows) на нескольких таймфреймах
- **Волатильность**: ATR относительно цены (высокая/низкая волатильность)

Режимы:
- `TRENDING_UP` / `TRENDING_DOWN` — сильный тренд
- `FLAT` — флэт/боковик
- `HIGH_VOLATILITY` / `LOW_VOLATILITY` — режим волатильности

**Адаптивные фильтры:**
- **В сильном тренде**: ослабляются требования к OBI и RSI (до `TREND_RSI_LIMIT_LOOSE = 75`)
- **Во флэте**: усиливаются требования к OBI и ужесточается RSI (до `FLAT_RSI_LIMIT_STRICT = 65`)
- **При высокой волатильности**: увеличивается ATR multiplier для SL (`HIGH_VOL_ATR_MULTIPLIER = 3.0`)
- **При низкой волатильности**: уменьшается ATR multiplier (`LOW_VOL_ATR_MULTIPLIER = 2.0`)

#### Мульти-таймфреймный анализ (Phase 1)

Файл: `strategies/analyzer.py` (`ManualTA`) и `strategies/signals.py` (`SignalProcessor`).

Бот проверяет тренд на нескольких таймфреймах:
- **1h**: краткосрочный тренд
- **4h**: среднесрочный тренд
- **1d**: долгосрочный тренд (опционально, если `CHECK_DAILY_TREND = True`)

**Логика:**
- Если дневная EMA200 существует и цена ниже неё → сигнал отклоняется (не торговать против дневного тренда, если `REJECT_AGAINST_DAILY_TREND = True`).
- Если 4h EMA200 существует и цена ниже неё → сигнал ослабляется.
- Общий тренд определяется агрегацией по всем таймфреймам.

**Кеширование:**
- Данные по таймфреймам кешируются на `MTF_CACHE_TTL_SECONDS` секунд для оптимизации.

#### Микроструктурный анализ (стакан)

Файл: `data/orderbook.py` (`OrderBookManager`) и `strategies/signals.py` (`SignalProcessor`).

Анализируется:
- **спред** между лучшими бид/аск:
  - фильтр `MAX_SPREAD_PERCENT` — отсекание неликвида;
- **Order Book Imbalance (OBI)**:
  - OBI = (Bids - Asks) / (Bids + Asks);
  - фильтр `IMBALANCE_THRESHOLD` — стакан должен быть «на стороне покупателей»;
  - адаптивный порог в зависимости от режима рынка;
- **глубина стакана** — проверка ликвидности.

#### Фильтры v16, перенесённые в v17

В `strategies/signals.py` (`SignalProcessor.analyze_full_context()`):

- **Объём (MIN_24H_VOLUME)** — отсечение неликвидных монет.
- **Тренд (EMA200)**:
  - рассчитывается EMA200 на нескольких таймфреймах;
  - проверка: цена выше/ниже EMA200.
- **RSI (перегрев)**:
  - фильтр адаптируется к режиму рынка (`RSI_LIMIT`, `TREND_RSI_LIMIT_LOOSE`, `FLAT_RSI_LIMIT_STRICT`).
- **Спред (MAX_SPREAD_PERCENT)** — максимум допустимый спред.
- **Пампы (MAX_PUMP_PERCENT)** — если монета уже выросла слишком сильно — игнорируем.
- **Инфляция токена (по желанию)** — через `CHECK_SUPPLY` и `supply_data.json`.

#### Логика принятия решения

При обнаружении всплеска (или триггера в REST-режиме) стратегия:

1. **Определяет режим рынка** (если `MARKET_REGIME_ENABLED = True`):
   - тренд/флэт, волатильность
   - адаптирует пороги фильтров

2. **Проверяет кластеризацию всплесков** (если `SPIKE_CLUSTER_ENABLED = True`):
   - требуется кластер (≥2 всплеска) ИЛИ улучшение OBI

3. **Собирает контекст по символу**:
   - текущая цена,
   - Z-Score,
   - RSI, EMA, ATR (на нескольких таймфреймах),
   - OBI, спред, объёмы,
   - режим рынка

4. **Прогоняет через фильтры**:
   - если **хоть один критичный фильтр не проходит** — сигнал отклоняется.

5. **Если всё ок**:
   - формируется **план сделки**: `entry`, `SL`, `TP`, риск, размер позиции (с адаптивным ATR multiplier);
   - создаётся запись в `signals` (таблица БД) с метаданными (режим рынка, тренды, кластер);
   - сигнал попадает в `ExecutionQueue` на исполнение.

#### Калибровка фильтров (Phase 1–2)

Поведение фильтров можно тонко настраивать через параметры в `config.py`:

- **Flat Mode**:
  - `FLAT_MODE_ENABLED`, `FLAT_ZSCORE_THRESHOLD`, `FLAT_OBI_THRESHOLD`, `FLAT_RSI_LIMIT`, `FLAT_IGNORE_TREND_CHECK`
  - Во флэте при сильных всплесках (большой Z-Score) ослабляются требования к OBI/RSI и проверке тренда.
- **Кластеризация всплесков**:
  - `SPIKE_CLUSTER_ADAPTIVE`, `SPIKE_CLUSTER_ZSCORE_BYPASS`
  - Для очень сильных всплесков допускается одиночный спайк без кластера, для средних — нужен OBI improvement.
- **Проверка дневного тренда**:
  - `DAILY_TREND_BYPASS_ZSCORE`, `DAILY_TREND_WARN_ONLY`
  - При экстремальном Z-Score или во флэте можно ослабить/отключить жёсткий запрет торговать против D1.
- **Pullback entry**:
  - `PULLBACK_ENTRY_ENABLED`, `EXTREME_ZSCORE_THRESHOLD`, `PULLBACK_BYPASS_ENABLED`
  - Для экстремальных сигналов бот входит сразу (без отката), для умеренных — ждёт pullback к EMA.
- **Расчёт Z-Score**:
  - `ZSCORE_ADAPTIVE_WINDOW`, `ZSCORE_LOW_VOLUME_THRESHOLD`, `ZSCORE_USE_MEDIAN`
  - В условиях низкой активности Z-Score считается более устойчиво (при необходимости с медианой).

### Как работает исполнение сделок (paper trading)

Файл: `core/execution.py` (`ExecutionEngine`).

#### Paper trading

Когда `PAPER_TRADING = True`:
- Используется **виртуальный баланс** `paper_balance` (по умолчанию `PAPER_START_BALANCE`, например 100 USDT).
- Все сделки — **симуляция**, реальные деньги не трогаются.

**При открытии позиции:**
1. Считается **equity** = `paper_balance + locked_margin`.
2. Считается **риск на сделку**:
   - `RISK_PER_TRADE_PCT` (например, 1% от equity),
   - `MAX_TOTAL_RISK_PCT` — суммарный риск по всем сделкам.
3. Рассчитывается **stake** (размер позиции), учитывая:
   - риск по стопу,
   - лимит доли в позиции `POSITION_SIZE_PCT`,
   - доступный free cash.
4. Баланс уменьшается на `stake`, `locked_margin` увеличивается на `stake`.
5. Симулируется **проскальзывание** `SLIPPAGE_PCT`:
   - `fill_entry = current_price * (1 + SLIPPAGE_PCT/100)`;
   - количество монет `qty = stake / fill_entry`.
6. Позиция сохраняется в `paper_positions`:
   - `entry`, `fill_entry`, `sl`, `tp`, `stake`, `qty`, `risk_amount`, `start_time`.

**При закрытии позиции:**
1. Считается цена выхода с проскальзыванием.
2. Учитываются **комиссии Bybit** (симуляция):
   - `TRADING_FEE_RATE` (по умолчанию 0.001 = 0.1% на сторону),
   - комиссия на вход + комиссия на выход.
3. Считается `PnL` в % и в долларах:
   - `pnl_amount = exit_value - stake - fee_open - fee_close`;
   - `paper_balance += stake + pnl_amount`;
   - `locked_margin` уменьшается.
4. Позиция удаляется из `paper_positions`, логируется в БД и отправляется красивое сообщение в Telegram.

#### Управление позицией

В `monitor_paper_positions()`:
- **Трейлинг-стоп**:
  - если прибыль ≥ `TRAIL_AFTER_PCT`, SL подтягивается вверх с отступом `TRAIL_OFFSET_PCT`.
- **Безубыток**:
  - если прибыль ≥ `BREAKEVEN_AFTER_PCT`, SL переносится в `entry`.
- **Частичная фиксация**:
  - если прибыль ≥ `PARTIAL_TP_PCT` и `tp1_taken=False`:
    - закрывается `PARTIAL_TP_SIZE` позиции (например, 50%);
    - пересчитывается stake/qty и риск.
- **Тайм-аут**:
  - если позиция живёт дольше `TIMEOUT_MINUTES` — закрывается по рынку.

### Автоматический выбор монет (авторанжирование)

#### Зачем нужно

Рынок постоянно меняется, поэтому **жёсткий список монет** быстро устаревает. Авторанжирование позволяет:
- автоматически находить **самые активные и ликвидные** пары;
- адаптироваться под рынок без ручного обновления списка;
- фокусироваться на тех монетах, где реально идут всплески объёма.

#### Как это работает

В `core/engine.py`:

1. При старте, если `AUTO_RANK_SYMBOLS = True`:
   - `TradingEngine._get_initial_symbols()`:
     - берёт все тикеры через `fetch_tickers()`;
     - фильтрует по:
       - суффиксу `/USDT:USDT`,
       - `IGNORE_LIST`,
       - минимальному 24h-объёму `AUTO_RANK_MIN_VOLUME_USDT`;
     - сортирует по 24h-объёму и берёт `AUTO_RANK_TOP_N`.
   - Этот список **устанавливается в `websocket_client.symbols`** до первого подключения.
2. WebSocket подключается и **подписывается на эти символы**.
3. Каждые `AUTO_RANK_INTERVAL_MINUTES` минут:
   - `_rank_symbols()`:
     - использует:
       - real-time объём из `sliding_window`,
       - Z-Score,
       - количество всплесков,
       - спред,
       - 24h-объём;
     - считает **score** для каждого символа;
     - сортирует и берёт топ-N.
   - `_auto_rank_loop()`:
     - сравнивает новый список с текущим;
     - если список изменился — вызывает `update_subscriptions(new_symbols)` у WebSocket-клиента;
     - логирует, сколько символов обновлено.

#### Включение авторанжирования

В `.env`:

```env
USE_WEBSOCKET=1
AUTO_RANK_SYMBOLS=1
AUTO_RANK_INTERVAL_MINUTES=30
AUTO_RANK_TOP_N=20
AUTO_RANK_MIN_VOLUME_USDT=1000000
```

Или в `config.py`:

```python
AUTO_RANK_SYMBOLS = True
AUTO_RANK_INTERVAL_MINUTES = 30
AUTO_RANK_TOP_N = 20
AUTO_RANK_MIN_VOLUME_USDT = 1_000_000
```

## 🤖 Telegram команды

Бот поддерживает следующие команды:

- `/start` - Запустить сканер рынка
- `/stop` - Остановить сканер
- `/status` - Статус бота и баланс (показывает активную стратегию)
- `/positions` - Список открытых позиций
- `/close <symbol>` - Закрыть позицию по символу
- `/close_all` - Закрыть все позиции
- `/stats` - Статистика сигналов и сделок
- `/strategy` - Список доступных стратегий и текущая активная
- `/strategy <name>` - Переключить стратегию (spike, range, mean_reversion, micro_trend)
- `/help` - Справка по командам

### Детальное описание команд

**`/start`** — запустить сканер:
- В REST-режиме — запускает цикл опроса рынка.
- В WebSocket-режиме — включает обработку WebSocket-сигналов.

**`/stop`** — остановить сканер:
- Стратегия перестаёт генерировать новые сигналы.
- Открытые позиции продолжают сопровождаться (SL/TP, трейлинг и т.д.).

**`/status`** — общий статус бота:
- Активен/остановлен;
- Бумажный / (в будущем) реальный режим;
- Бумажный баланс, заблокированный маржин, equity;
- Кол-во открытых позиций;
- Режим: **REST** или **WebSocket**;
- **Активная стратегия** (spike, range, mean_reversion, micro_trend);
- Ограничения (макс. позиций, риск на сделку и т.д.).

**`/positions`** — открытые позиции:
- Список всех **paper-позиций** с:
  - символом,
  - суммой,
  - entry/SL/TP,
  - текущей ценой,
  - `PnL` (% и $) с цветовым индикатором,
  - временем открытия и длительностью.
- Inline-кнопки:
  - «🚪 Закрыть [SYMBOL]» — закрыть конкретную позицию;
  - «📈 График» — открыть график Bybit;
  - в конце — «⚠️ Закрыть все позиции».

**`/close SYMBOL`** — закрыть конкретную позицию:
- пример: `/close BTC/USDT:USDT`.

**`/stats`** — статистика:
- Сигналы:
  - принято/отклонено,
  - общее количество,
  - acceptance rate.
- Сделки:
  - win/loss,
  - winrate,
  - средний PnL.
- Баланс (paper).
- WebSocket:
  - latency (если в WebSocket-режиме).
- **Z-Score (топ-N)**:
  - топ активных символов по |Z-Score|;
  - выводится динамический список (топ-2, топ-3, топ-5 и т.д.).

**`/strategy`** — управление стратегиями:
- Показывает список всех доступных стратегий и их статус (включена/выключена);
- Отмечает текущую активную стратегию;
- Показывает доступные названия для переключения: `spike`, `range`, `mean_reversion`, `micro_trend`;
- Пример: `/strategy` покажет:
  - ✅ ⚡ Spike (всплески объема) 👈 **АКТИВНА**
  - ✅ 📊 Range Trading (торговля в диапазоне)
  - ✅ 🔄 Mean Reversion (откат к среднему)
  - ✅ 📈 Micro-Trend (микро-тренды)
  - 📝 Доступные названия: `spike`, `range`, `mean_reversion`, `micro_trend`

**`/strategy <name>`** — переключить стратегию:
- `<name>` может быть: `spike`, `range`, `mean_reversion`, `micro_trend`;
- Пример: `/strategy range` переключит на Range Trading стратегию;
- Стратегия должна быть включена в конфиге (например, `RANGE_TRADING_ENABLED=1`);
- **⚠️ Важно:** При переключении стратегии проверяются открытые сделки. Если есть открытые сделки, переключение блокируется с предупреждением: "Закройте все сделки, остановите бота и переключите стратегию";
- При успешном переключении статистика и бумажный баланс обнуляются для новой стратегии.

**`/clear`** — очистить статистику и баланс:
- Очищает статистику сигналов и сделок для текущей активной стратегии;
- Обнуляет бумажный баланс до начального значения (`PAPER_START_BALANCE`);
- **⚠️ Важно:** Если есть открытые сделки, очистка блокируется с предупреждением: "Закройте все сделки перед очисткой статистики";
- Используется для сброса статистики при тестировании новой стратегии.

**`/help`** — список команд и краткое описание.

### Нотификации в Telegram

Бот присылает:
- при **старте**:
  - `🚀 Crypro HFT Started...`,
  - `📡 Режим: WebSocket` или `REST`.
- при **открытии позиции**:
  - символ, размер, количество;
  - entry/SL/TP;
  - риск/награда (в % и $);
  - R:R;
  - inline-кнопки: **График**, **Позиции**.
- при **закрытии позиции**:
  - результат (win/loss/timeout),
  - PnL % и $,
  - длительность,
  - комиссии,
  - причина (TP/SL/timeout/manual).

## 💾 Хранение данных

### SQLite (по умолчанию)

Данные сохраняются в `bot_storage.sqlite`:
- `signals` - все сигналы (принятые/отклонённые) с метаданными (режим рынка, тренды, кластеры)
- `trades` - открытие/закрытие сделок
- `logs` - технические события
- `health` - heartbeat для мониторинга

### PostgreSQL (опционально)

Для использования PostgreSQL:

1. Установите `psycopg`: `pip install psycopg[binary]`
2. Установите `USE_POSTGRES=1` в окружении
3. Настройте подключение через `PG_DSN` или отдельные параметры

Схема создаётся автоматически при первом запуске.

## 🛠️ Утилиты

### Диагностика символа

```bash
python tools/xray.py
```

Проверяет все фильтры для конкретного символа.

### Проверка рынка

```bash
python tools/check_market.py
```

Анализирует изменения объёмов на рынке.

### Бэктестинг

```bash
python tools/backtest.py --symbol BTC/USDT:USDT --data data/BTC_USDT_USDT_5m.csv
```

### Экспорт данных

```bash
python tools/export_db.py --output trades.csv
```

### Healthcheck

```bash
python healthcheck.py
```

Проверяет работоспособность бота (возвращает 0/1/2).

## 📊 Мониторинг

### Статистика через Telegram

Команда `/stats` показывает:
- Количество принятых/отклонённых сигналов
- Win/Loss статистику и winrate
- Средний PnL
- Количество открытых позиций
- WebSocket latency (в WebSocket режиме)
- Текущие Z-Score значения (в WebSocket режиме)

### Healthcheck

Скрипт `healthcheck.py` проверяет heartbeat в БД:
- `0` - бот работает нормально
- `1` - бот не отвечает (heartbeat старше 60 сек)
- `2` - ошибка подключения к БД

## 🖥️ Systemd сервис

Для запуска бота как системного сервиса создайте файл `/etc/systemd/system/crypto_hft.service`:

**Вариант 1: Явное указание переменных окружения (рекомендуется)**

```ini
[Unit]
Description=Crypro HFT - Crypto HFT Trading Bot
After=network-online.target

[Service]
Type=simple
User=your_user
WorkingDirectory=/opt/crypto_hft
Environment="PYTHONUNBUFFERED=1"
Environment="USE_WEBSOCKET=1"
EnvironmentFile=-/opt/crypto_hft/.env
ExecStart=/opt/crypto_hft/venv/bin/python /opt/crypto_hft/main.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

**Вариант 2: Загрузка из .env файла**

```ini
[Unit]
Description=Crypro HFT - Crypto HFT Trading Bot
After=network-online.target

[Service]
Type=simple
User=your_user
WorkingDirectory=/opt/crypto_hft
Environment="PYTHONUNBUFFERED=1"
EnvironmentFile=-/opt/crypto_hft/.env
ExecStart=/opt/crypto_hft/venv/bin/python /opt/crypto_hft/main.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

**Важно:** 
- Префикс `-` перед путем к `.env` означает, что файл опционален (не будет ошибки, если файла нет)
- Если используете `.env`, добавьте туда `USE_WEBSOCKET=1`
- После изменения unit файла выполните: `sudo systemctl daemon-reload`

**Управление сервисом:**

```bash
# Запустить сервис
sudo systemctl start crypto_hft.service

# Остановить сервис
sudo systemctl stop crypto_hft.service

# Перезапустить сервис
sudo systemctl restart crypto_hft.service

# Проверить статус
sudo systemctl status crypto_hft.service

# Включить автозапуск при загрузке системы
sudo systemctl enable crypto_hft.service

# Просмотр логов
sudo journalctl -u crypto_hft.service -f
```

**Обновление на сервере:**

```bash
cd /opt/crypto_hft

# Остановить сервис
sudo systemctl stop crypto_hft.service

# Получить обновления
git pull origin main

# Обновить зависимости (если нужно)
source venv/bin/activate
pip install -r requirements.txt --upgrade

# Запустить сервис
sudo systemctl start crypto_hft.service

# Проверить статус
sudo systemctl status crypto_hft.service
```

**Полезные алиасы:**

```bash
alias sgupdate='cd /opt/crypto_hft && git pull --rebase origin main && sudo systemctl restart crypto_hft.service'
alias sglog='journalctl -u crypto_hft.service -f -o cat'
alias sglog_nonoise="journalctl -u crypto_hft.service -f -o cat | grep --line-buffered -vE '(🔍|📡|ℹ️|WebSocket Dashboard|проверка|пропускаю|условия не выполнены|Список символов не изменился)'"
```

## 🔧 Разработка

### Структура проекта

Проект следует принципам Clean Architecture:
- **core/** - бизнес-логика и движок
- **data/** - работа с данными (WebSocket, БД)
- **strategies/** - торговые стратегии
- **telegram/** - интеграция с Telegram

### Тестирование

```bash
# Запуск тестов
python -m pytest tests/

# Или отдельные тесты
python tests/test_ta.py
python tests/test_execution.py
python tests/test_market_regime.py
python tests/test_volume_cluster.py
python tests/test_mtf_filters.py
```

## 📝 Примечания

- **Paper Trading**: По умолчанию включен режим paper trading. Все сделки виртуальные, деньги не тратятся.
- **Реальная торговля**: Для реальной торговли установите `PAPER_TRADING = False` в `config.py` (требует дополнительной настройки).
- **WebSocket**: Для использования WebSocket режима требуется установка `websockets` библиотеки.
- **PostgreSQL**: Опциональная зависимость `psycopg[binary]` для работы с PostgreSQL.
- **Phase 1 функции**: Новые функции (Market Regime Detection, Multi-Timeframe Filters, Volume Spike Clustering) включены по умолчанию, но могут быть отключены через переменные окружения.
- **Phase 3 функции**: Мультистратегийный режим позволяет переключаться между стратегиями для работы в разных режимах рынка. По умолчанию активна Spike стратегия. Другие стратегии можно включить через конфиг и переключить через Telegram или конфиг.

## 🚨 Важные предупреждения

1. **Тестирование**: Всегда тестируйте стратегии в paper trading режиме перед реальной торговлей.
2. **Риски**: Криптовалютная торговля сопряжена с высокими рисками. Используйте только те средства, которые можете позволить себе потерять.
3. **API ключи**: Никогда не публикуйте свои API ключи. Используйте `.env` файл и добавьте его в `.gitignore`.

## 📄 Лицензия

Проект для образовательных целей. Используйте на свой риск.

## 🔗 Полезные ссылки

- [Bybit API Documentation](https://bybit-exchange.github.io/docs/)
- [CCXT Documentation](https://docs.ccxt.com/)
- [Telegram Bot API](https://core.telegram.org/bots/api)
