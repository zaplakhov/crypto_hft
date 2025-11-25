🦁 Beast Bot (Crypto HFT Scalper)
Version: 16.0 (REST Edition)

Status: Active Development / Paper Trading Mode

Exchange: Bybit (Unified Trading Account)

📖 Описание
Beast Bot — асинхронный скальпер для USDT-перпетуалов Bybit. Отслеживает всплески объёма/цены, фильтрует по микроструктуре и базовым индикаторам, открывает paper-сделки с управлением риском и уведомлениями в Telegram.

🛠 Технологический стек
- Python 3.10+, asyncio
- ccxt (REST), aiohttp
- pandas, numpy
- SQLite для сигналов/сделок/логов
- Telegram Bot API (управление и алерты)

⚙️ Логика и защита
- Скан USDT-пар каждые 2 секунды (REST `fetch_tickers`).
- Триггеры: всплеск объёма (SPIKE_THRESHOLD_USDT) или скачок цены (PRICE_JUMP_PERCENT) при положительном проценте.
- Фильтры (опционально включаются): тренд EMA200 1h, RSI лимит, спред, дисбаланс стакана, анти-pump, проверка инфляции (CG).
- Риск: ATR-бейзed SL/TP, трейлинг-стоп (`TRAIL_AFTER_PCT`/`TRAIL_OFFSET_PCT`), тайм-аут позиции (`TIMEOUT_MINUTES`), кулдауны на символ.

🖥 Управление через Telegram
- Команды: `/start`, `/stop`, `/status`, `/positions`, `/close <symbol>`, `/close_all`, `/stats`, `/help`.
- Уведомления о входах/выходах, ссылки на график Bybit.

📂 Структура проекта
crypto_hft/
├── main.py           — основной движок, сигнал/фильтры/исполнение
├── config.py         — настройки (пороги, режимы, трейлинг/тайм-аут)
├── storage.py        — SQLite (signals/trades/logs)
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

3) Конфигурация (config.py)
   TESTNET_MODE=True/False
   PAPER_TRADING=True (по умолчанию paper)
   Настройте пороги: MIN_24H_VOLUME, SPIKE_THRESHOLD_USDT, PRICE_JUMP_PERCENT, TRAIL_AFTER_PCT, TIMEOUT_MINUTES и т.д.

4) Запуск
   python main.py

ℹ️ Примечания
- Работает только в режиме REST (ccxt.pro/websocket не используется).
- Данные сигналов/сделок/логов — в SQLite `bot_storage.sqlite`.
- Для продакшн используйте systemd + автоперезапуск, мониторьте `/stats` и логи.
