# Архитектура Crypro HFT

## Обзор

Crypro HFT построен на принципах Clean Architecture с разделением на слои:
- **Core** - бизнес-логика и движок
- **Data** - работа с данными (WebSocket, БД)
- **Strategies** - торговые стратегии
- **Telegram** - интеграция с Telegram

## Компоненты

### Core Layer

#### `core/engine.py` - TradingEngine
Главный движок бота, управляющий всеми компонентами.

**Основные функции:**
- Инициализация всех компонентов
- Управление REST и WebSocket режимами
- Координация работы стратегий и исполнения
- Мониторинг позиций

**Ключевые методы:**
- `run()` - главный event loop
- `_rest_strategy_loop()` - цикл анализа в REST режиме
- `_websocket_strategy_loop()` - цикл анализа в WebSocket режиме
- `_init_websocket_mode()` - инициализация WebSocket компонентов

#### `core/execution.py` - ExecutionEngine
Управление исполнением ордеров (paper и real trading).

**Основные функции:**
- Paper trading симуляция
- Управление виртуальным балансом
- Мониторинг открытых позиций
- Трейлинг-стоп, безубыток, частичная фиксация
- Оптимизация входа через `EntryOptimizer` (ожидание pullback к EMA на младшем ТФ, расчет качества входа, динамический размер позиции)
- Многоступенчатый выход (TP1/TP2, поднятие SL после TP1)
- ExecutionQueue для асинхронного исполнения

#### `core/risk_manager.py` - RiskManager
Расчет рисков и торговых планов.

**Основные функции:**
- Расчет SL/TP на основе ATR (базовый план)
- Структурный план TP/SL на основе swing-high/low и уровней объема (через данные из `StructuralLevelsDetector`)
- Поддержка гибридного режима плана (`plan_mode='atr'|'structural'|'hybrid'`)
- Расчет многоступенчатого плана (TP1/TP2, `sl_after_tp1`) для ExecutionEngine
- Проверка защиты от скамов
- Управление размером позиций

#### `core/logger.py` - Logger
Централизованное логирование с временными метками.

### Data Layer

#### `data/feed.py` - BybitWebsocketClient
WebSocket клиент для получения данных в реальном времени.

**Основные функции:**
- Подключение к Bybit WebSocket API
- Автопереподключение при разрыве соединения
- Ping/pong для поддержания соединения
- Подписка на trades и orderbook

#### `data/sliding_window.py` - MultiSymbolSlidingWindow
Sliding window для расчета объёмов в реальном времени.

**Основные функции:**
- Хранение сделок в deque (O(1) сложность)
- Расчет объёма за последние X секунд
- Поддержка множества символов

#### `data/orderbook.py` - OrderBookManager
Локальный кеш стакана заявок и расчет OBI.

**Основные функции:**
- Обновление стакана через WebSocket deltas
- Расчет Order Book Imbalance (OBI)
- Расчет спреда и глубины стакана

#### `storage.py` / `storage_pg.py`
Хранилище данных (SQLite/PostgreSQL).

**Таблицы:**
- `signals` - все сигналы (принятые/отклонённые)
- `trades` - открытие/закрытие сделок
- `logs` - технические события
- `health` - heartbeat для мониторинга

### Strategies Layer

#### `strategies/volume_spike.py` - VolumeSpikeDetector
Детектор всплесков объёма на основе Z-Score.

**Основные функции:**
- Расчет Z-Score для объёмов
- Поддержка rolling history
- Триггер сигнала при Z-Score > threshold

#### `strategies/signals.py` - SignalProcessor
Логика принятия решений и фильтры.

**Основные функции:**
- `analyze_full_context()` - полный анализ контекста
- `check_global_trend()` - проверка тренда (EMA200, мульти-таймфрейм)
- Интеграция всех фильтров (RSI, спред, стакан, supply, market regime, volume spike clustering)
- Формирование торгового плана через `RiskManager` с учетом структурных уровней и режима рынка

**Фильтры:**
- Объём (MIN_24H_VOLUME)
- Тренд (EMA200 на 1h)
- RSI (перегрев)
- Спред (MAX_SPREAD_PERCENT)
- Дисбаланс стакана (IMBALANCE_THRESHOLD)
- Защита от пампов (MAX_PUMP_PERCENT)
- Инфляция токена (CoinGecko)

#### `strategies/analyzer.py` - ManualTA
Технический анализ (RSI, ATR, EMA).

#### `strategies/structural_levels.py` - StructuralLevelsDetector
Определение структурных уровней рынка для Phase 2.

**Основные функции:**
- Поиск swing highs / swing lows (локальные экстремумы)
- Выделение уровней максимального/минимального объема (простая volume profile аппроксимация)
- Получение недавних экстремумов (recent high/low)
- Предоставление агрегированных уровней для `RiskManager` и `SignalProcessor` при расчете структурного TP/SL и multi-TP плана

### Telegram Layer

#### `telegram/bot_service.py`
Telegram бот для управления и уведомлений.

**Компоненты:**
- `TelegramNotifier` - отправка уведомлений
- `TelegramController` - обработка команд

**Команды:**
- `/start`, `/stop` - управление сканером
- `/status`, `/positions` - информация о позициях
- `/close`, `/close_all` - закрытие позиций
- `/stats` - статистика
- `/help` - справка

## Потоки данных

### REST режим (v16)

```
Exchange (REST) → TradingEngine → SignalProcessor → ExecutionEngine → Storage
                     ↓
              TelegramController
```

1. Каждые 2 секунды: `fetch_tickers()`
2. Анализ изменений объёма/цены
3. Применение фильтров
4. Исполнение сигналов (paper/real)
5. Мониторинг позиций

### WebSocket режим (v17)

```
BybitWebSocket → BybitWebsocketClient → SlidingWindow → VolumeSpikeDetector
                                                          ↓
                                                    SignalProcessor
                                                          ↓
                                                    ExecutionQueue → ExecutionEngine → Storage
                                                          ↓
                                                    TelegramController
```

1. WebSocket получает trades и orderbook в реальном времени
2. SlidingWindow обновляется с каждой сделкой
3. VolumeSpikeDetector рассчитывает Z-Score
4. При Z-Score > threshold: SignalProcessor анализирует контекст
5. Сигналы отправляются в ExecutionQueue
6. ExecutionEngine исполняет сигналы асинхронно

## Конфигурация

Все настройки в `config.py`:

- **Режимы**: TESTNET_MODE, PAPER_TRADING, USE_WEBSOCKET
- **Триггеры**: SPIKE_THRESHOLD_USDT, PRICE_JUMP_PERCENT
- **Фильтры**: CHECK_TREND, CHECK_RSI, CHECK_SPREAD и т.д.
- **Калибровка фильтров (Phase 1–2)**:
  - Flat Mode: FLAT_MODE_ENABLED, FLAT_ZSCORE_THRESHOLD, FLAT_OBI_THRESHOLD, FLAT_RSI_LIMIT, FLAT_IGNORE_TREND_CHECK
  - Кластеризация всплесков: SPIKE_CLUSTER_ADAPTIVE, SPIKE_CLUSTER_ZSCORE_BYPASS
  - Дневной тренд: DAILY_TREND_BYPASS_ZSCORE, DAILY_TREND_WARN_ONLY
  - Pullback entry: PULLBACK_ENTRY_ENABLED, EXTREME_ZSCORE_THRESHOLD, PULLBACK_BYPASS_ENABLED
  - Z-Score: ZSCORE_ADAPTIVE_WINDOW, ZSCORE_LOW_VOLUME_THRESHOLD, ZSCORE_USE_MEDIAN
- **Риски**: RISK_PER_TRADE_PCT, MAX_TOTAL_RISK_PCT
- **WebSocket**: WEBSOCKET_SYMBOLS, ZSCORE_THRESHOLD

## Расширение

### Добавление новой стратегии

1. Создать класс в `strategies/`
2. Реализовать метод детекции сигналов
3. Интегрировать в `TradingEngine`

### Добавление нового фильтра

1. Добавить проверку в `SignalProcessor.analyze_full_context()`
2. Добавить параметры в `config.py`
3. Обновить логирование

### Добавление нового хранилища

1. Реализовать интерфейс как в `Storage`/`PGStorage`
2. Методы: `log_signal()`, `log_trade_open()`, `log_trade_close()`, `log_event()`, `heartbeat()`, `get_stats()`, `get_health()`

