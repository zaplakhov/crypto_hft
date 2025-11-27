🦁 Crypro HFT (Crypto HFT Scalper)
Version: 16.0 (REST Edition)

Status: Active Development / Paper Trading Mode

Exchange: Bybit (Unified Trading Account)

📖 Описание
Crypro HFT — асинхронный скальпер для USDT-перпетуалов Bybit. Отслеживает всплески объёма/цены, фильтрует по микроструктуре и базовым индикаторам, открывает paper-сделки с управлением риском и уведомлениями в Telegram.

🛠 Технологический стек
- Python 3.10+, asyncio
- ccxt (REST), aiohttp
- pandas, numpy
- SQLite или PostgreSQL для сигналов/сделок/логов
- Telegram Bot API (управление и алерты)

⚙️ Логика и защита
- Скан USDT-пар каждые 2 секунды (REST `fetch_tickers`).
- Триггеры: всплеск объёма (SPIKE_THRESHOLD_USDT) или скачок цены (PRICE_JUMP_PERCENT) при положительном проценте.
- Фильтры (опционально включаются): тренд EMA200 1h, RSI лимит, спред, дисбаланс стакана, анти-pump, проверка инфляции (CG).
- Риск: ATR-бейзed SL/TP, трейлинг-стоп (`TRAIL_AFTER_PCT`/`TRAIL_OFFSET_PCT`), безубыток (`BREAKEVEN_AFTER_PCT`), частичная фиксация (`PARTIAL_TP_PCT`/`PARTIAL_TP_SIZE`), лимиты риска по позиции/портфелю, тайм-аут позиции (`TIMEOUT_MINUTES`), кулдауны на символ, учёт проскальзывания и комиссий.

🖥 Управление через Telegram
- Команды: `/start`, `/stop`, `/status`, `/positions`, `/close <symbol>`, `/close_all`, `/stats`, `/help`.
- Уведомления о входах/выходах, ссылки на график Bybit.

📂 Структура проекта
crypto_hft/
├── main.py           — основной движок, сигнал/фильтры/исполнение
├── config.py         — настройки (пороги, режимы, трейлинг/тайм-аут)
├── storage.py        — SQLite (signals/trades/logs)
├── storage_pg.py     — PostgreSQL backend с тем же интерфейсом
├── xray.py           — ручной диагност одной монеты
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
   Настройте пороги: MIN_24H_VOLUME, SPIKE_THRESHOLD_USDT, PRICE_JUMP_PERCENT, TRAIL_AFTER_PCT, TIMEOUT_MINUTES и т.д.

4) Запуск
   python main.py

ℹ️ Примечания
- Работает только в режиме REST (ccxt.pro/websocket не используется).
- Данные сигналов/сделок/логов — в SQLite `bot_storage.sqlite` или в PostgreSQL (схема создаётся на старте).
- `healthcheck.py` читает heartbeat из SQLite; для PostgreSQL используйте свой probe/запрос к таблице `health`.
- Для продакшн используйте systemd + автоперезапуск, мониторьте `/stats` и логи.
