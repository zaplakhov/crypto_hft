# Beast Bot v17.0 (HFT Hybrid Edition)

## 1. Обзор обновления
Переход с архитектуры REST-поллинга (v16) на гибридную событийно-ориентированную архитектуру (v17).
**Цель:** Снижение задержки получения данных с 2000 мс (REST) до 20-50 мс (WebSocket) для реализации стратегии **Volume Spike Detector** с микроструктурным анализом.

**Ключевое изменение:** Использование библиотеки `websockets` (или `aiohttp`) для получения публичных данных (бесплатно) и сохранение `ccxt` (Free) только для исполнения ордеров.

## 2. Архитектурные изменения

### 2.1. Новая структура проекта (Refactoring)
Текущий монолитный `main.py` будет разделен на модули по принципу Clean Architecture:

```text
/crypto_hft
├── /config           # Конфигурация (расширение текущего config.py)
├── /core
│   ├── engine.py     # Main Event Loop (замена main.py)
│   ├── execution.py  # Обертка над CCXT (Order Execution)
│   └── logger.py     # Логирование (адаптация текущего)
├── /data
│   ├── feed.py       # WebSocket Client (Bybit Public Stream)
│   ├── storage.py    # Работа с БД (сохраняем SQLite/PG из v16)
│   └── orderbook.py  # Локальный стакан и OBI
├── /strategies
│   ├── analyzer.py   # Расчет Z-Score, Sliding Window Volume
│   └── signals.py    # Логика принятия решений
├── /telegram         # Перенос логики бота из main.py
└── main.py           # Точка входа (запуск тасков)