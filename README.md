# crypto_hft

🚀 Beast Bot v16.0 (REST)

- Async скальпер для Bybit USDT-perp
- Сигналы по всплеску объёма/цены + фильтры (тренд EMA200, RSI, спред, OB дисбаланс, анти-pump)
- Paper-trading с трейлингом и тайм-аутом позиций
- Telegram управление: /start /stop /status /positions /close /close_all /stats
- Хранение сигналов/сделок/логов в SQLite (`bot_storage.sqlite`)
- REST-only (ccxt), без платного websocket
- Бумажный баланс задаётся в config (`PAPER_START_BALANCE`), учитывается при открытии/закрытии; в real-режиме проверяется свободный USDT на бирже перед сделкой (сама реал-торговля пока заглушка)

## Установка
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## Настройка .env
```
TG_BOT_TOKEN=...
TG_CHAT_ID=...
BYBIT_MAINNET_API_KEY=...
BYBIT_MAINNET_SECRET=...
# для тестнета: BYBIT_TESTNET_API_KEY/SECRET + TESTNET_MODE=True в config.py
```

## Запуск
```bash
python main.py
```

## /stats
Показывает принятые/отклонённые сигналы, win/loss и winrate, средний PnL, количество открытых позиций, возраст heartbeat.

## Healthcheck
Скрипт `python healthcheck.py` возвращает 0/1/2 и печатает статус по heartbeat в SQLite.

## systemd (пример)
```
[Unit]
Description=Beast Bot
After=network-online.target

[Service]
WorkingDirectory=/path/to/crypto_hft
Environment="PYTHONUNBUFFERED=1"
ExecStart=/path/to/crypto_hft/venv/bin/python main.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```
Healthcheck в systemd: можно добавить `WatchdogSec=60` и запускать `ExecStartPre=/path/to/crypto_hft/venv/bin/python healthcheck.py`.
