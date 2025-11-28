🦁 Crypro HFT (Crypto HFT Scalper)
Version: 17.0 (Multi-Strategy Edition)

Status: Active Development / Paper Trading Mode

Exchange: Bybit (Unified Trading Account)

📖 Описание
Crypro HFT — асинхронный скальпер для USDT-перпетуалов Bybit. Отслеживает всплески объёма/цены, фильтрует по микроструктуре и базовым индикаторам, открывает paper-сделки с управлением риском и уведомлениями в Telegram. Поддерживает несколько торговых стратегий для разных режимов рынка (Phase 3).

🛠 Технологический стек
- Python 3.10+, asyncio
- ccxt (REST), aiohttp, websockets
- pandas, numpy
- SQLite или PostgreSQL для сигналов/сделок/логов
- Telegram Bot API (управление и алерты)

⚙️ Логика и защита
- Скан USDT-пар каждые 2 секунды (REST `fetch_tickers`) или WebSocket в реальном времени.
- **Мультистратегийный режим (Phase 3)**: Поддержка 4 стратегий:
  - Spike Strategy: торговля на всплесках объема (основная)
  - Range Trading: торговля в диапазоне между уровнями поддержки/сопротивления
  - Mean Reversion: откат к среднему значению при сильных отклонениях
  - Micro-Trend: следование микро-трендам на малых таймфреймах
- Триггеры: всплеск объёма (SPIKE_THRESHOLD_USDT) или скачок цены (PRICE_JUMP_PERCENT) при положительном проценте (для Spike стратегии).
- Фильтры (опционально включаются): тренд EMA200 1h, RSI лимит, спред, дисбаланс стакана, анти-pump, проверка инфляции (CG).
- Риск: ATR-бейзed SL/TP, трейлинг-стоп (`TRAIL_AFTER_PCT`/`TRAIL_OFFSET_PCT`), безубыток (`BREAKEVEN_AFTER_PCT`), частичная фиксация (`PARTIAL_TP_PCT`/`PARTIAL_TP_SIZE`), лимиты риска по позиции/портфелю, тайм-аут позиции (`TIMEOUT_MINUTES`), кулдауны на символ, учёт проскальзывания и комиссий.

🖥 Управление через Telegram
- Команды: `/start`, `/stop`, `/status`, `/positions`, `/close <symbol>`, `/close_all`, `/stats`, `/strategy`, `/strategy <name>`, `/help`.
- Уведомления о входах/выходах, ссылки на график Bybit.
- Переключение стратегий через команду `/strategy`.

📂 Структура проекта
crypto_hft/
├── main.py           — основной движок, сигнал/фильтры/исполнение
├── config.py         — настройки (пороги, режимы, трейлинг/тайм-аут, стратегии)
├── storage.py        — SQLite (signals/trades/logs)
├── storage_pg.py     — PostgreSQL backend с тем же интерфейсом
├── core/             — основной движок
│   ├── engine.py     — главный event loop (REST/WebSocket)
│   ├── execution.py  — исполнение ордеров (paper/real)
│   ├── risk_manager.py — управление рисками
│   └── logger.py     — логирование
├── strategies/       — торговые стратегии
│   ├── base_strategy.py      — базовый класс для всех стратегий
│   ├── strategy_router.py    — маршрутизатор стратегий
│   ├── spike_strategy.py     — Spike стратегия (всплески объема)
│   ├── range_trading.py      — Range Trading стратегия (Phase 3)
│   ├── mean_reversion.py     — Mean Reversion стратегия (Phase 3)
│   ├── micro_trend.py        — Micro-Trend стратегия (Phase 3)
│   ├── volume_spike.py        — Z-Score детектор всплесков
│   ├── signals.py             — логика принятия решений
│   ├── analyzer.py           — технический анализ (RSI, ATR, EMA)
│   ├── market_regime.py      — определение режима рынка
│   ├── structural_levels.py  — определение структурных уровней
│   └── entry_optimizer.py    — оптимизация входа
├── data/             — работа с данными
│   ├── feed.py       — WebSocket клиент (Bybit)
│   ├── sliding_window.py — Sliding window для объёмов
│   └── orderbook.py  — локальный стакан и OBI
├── telegram/         — Telegram бот
│   └── bot_service.py — уведомления и управление
├── tools/            — утилиты
│   ├── backtest.py   — бэктестинг стратегий
│   ├── export_db.py  — экспорт данных из БД
│   ├── fetch_history.py — загрузка исторических данных
│   └── xray.py       — ручной диагност одной монеты
├── requirements.txt  — зависимости
├── supply_data.json  — кеш инфляции токенов
└── tests/            — базовые unit-тесты (TA и риск-менеджмент)

🚀 Установка и запуск
1) Подготовка
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt

2) Настройка (.env)
   TG_BOT_TOKEN=...
   TG_CHAT_ID=...
   BYBIT_MAINNET_API_KEY=...
   BYBIT_MAINNET_SECRET=...
   # при TESTNET_MODE=True использовать тестовые ключи
   # опционально: USE_POSTGRES=1 (+ PG_DSN или PG_HOST/PORT/DATABASE/USER/PASSWORD/PG_SSLMODE)
   # опционально: RESET_STATS_ON_START=1 чтобы очистить статистику при запуске

3) Конфигурация (config.py)
   TESTNET_MODE=True/False
   PAPER_TRADING=True (по умолчанию paper)
   USE_WEBSOCKET=False/True (True для WebSocket режима)
   ACTIVE_STRATEGY=spike  # 'spike', 'range', 'mean_reversion', 'micro_trend'
   Настройте пороги: MIN_24H_VOLUME, SPIKE_THRESHOLD_USDT, PRICE_JUMP_PERCENT, TRAIL_AFTER_PCT, TIMEOUT_MINUTES и т.д.
   Настройте параметры стратегий: RANGE_TRADING_ENABLED, MEAN_REVERSION_ENABLED, MICRO_TREND_ENABLED и их параметры

4) Запуск
   python main.py

ℹ️ Примечания
- Поддерживает REST (v16) и WebSocket (v17) режимы.
- Мультистратегийный режим (Phase 3): поддержка 4 стратегий для разных режимов рынка.
- Данные сигналов/сделок/логов — в SQLite `bot_storage.sqlite` или в PostgreSQL (схема создаётся на старте).
- `healthcheck.py` читает heartbeat из SQLite; для PostgreSQL используйте свой probe/запрос к таблице `health`.
- Для продакшн используйте systemd + автоперезапуск, мониторьте `/stats` и логи.
- Переключение стратегий доступно через конфиг (`ACTIVE_STRATEGY`) или Telegram команду `/strategy`.
