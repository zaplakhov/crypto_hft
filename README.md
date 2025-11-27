# 🦁 Beast Bot v17.0 (HFT Hybrid Edition)

Асинхронный высокочастотный торговый бот для криптовалютных рынков с поддержкой REST и WebSocket режимов.

## 📋 Описание

Beast Bot — это HFT скальпер для USDT-перпетуалов Bybit, который отслеживает всплески объёма и цены в реальном времени. Бот использует микроструктурный анализ рынка, фильтрует сигналы по множеству критериев и выполняет paper-trading с полным управлением рисками.

### Ключевые особенности

- **Гибридная архитектура**: Поддержка REST (v16) и WebSocket (v17) режимов
- **Низкая задержка**: WebSocket режим снижает задержку получения данных с 2000 мс до 20-50 мс
- **Volume Spike Detector**: Z-Score анализ всплесков объёма в реальном времени
- **Микроструктурный анализ**: Order Book Imbalance (OBI), спред, глубина стакана
- **Управление рисками**: ATR-based SL/TP, трейлинг-стоп, безубыток, частичная фиксация
- **Telegram интеграция**: Полное управление и уведомления через Telegram бота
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
│   ├── volume_spike.py  # Z-Score детектор всплесков
│   ├── signals.py       # Логика принятия решений
│   └── analyzer.py      # Технический анализ (RSI, ATR, EMA)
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
    └── test_ta.py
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
RSI_LIMIT = 70            # Максимальный RSI
MAX_PUMP_PERCENT = 30.0   # Максимальный рост цены (%)
MAX_SPREAD_PERCENT = 0.5  # Максимальный спред (%)
IMBALANCE_THRESHOLD = 1.1 # Минимальный дисбаланс стакана

# Управление рисками
ATR_MULTIPLIER = 2.5      # Множитель ATR для SL/TP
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

## 🤖 Telegram команды

Бот поддерживает следующие команды:

- `/start` - Запустить сканер рынка
- `/stop` - Остановить сканер
- `/status` - Статус бота и баланс
- `/positions` - Список открытых позиций
- `/close <symbol>` - Закрыть позицию по символу
- `/close_all` - Закрыть все позиции
- `/stats` - Статистика сигналов и сделок
- `/help` - Справка по командам

## 💾 Хранение данных

### SQLite (по умолчанию)

Данные сохраняются в `bot_storage.sqlite`:
- `signals` - все сигналы (принятые/отклонённые)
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
Description=Beast Bot v17.0 - Crypto HFT Trading Bot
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
Description=Beast Bot v17.0 - Crypto HFT Trading Bot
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
```

## 📝 Примечания

- **Paper Trading**: По умолчанию включен режим paper trading. Все сделки виртуальные, деньги не тратятся.
- **Реальная торговля**: Для реальной торговли установите `PAPER_TRADING = False` в `config.py` (требует дополнительной настройки).
- **WebSocket**: Для использования WebSocket режима требуется установка `websockets` библиотеки.
- **PostgreSQL**: Опциональная зависимость `psycopg[binary]` для работы с PostgreSQL.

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
