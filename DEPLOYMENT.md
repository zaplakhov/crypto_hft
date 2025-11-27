# Инструкция по развертыванию на сервере

## Быстрое обновление

Используйте алиас для обновления:

```bash
alias sgupdate='cd /opt/crypto_hft && git pull --rebase origin main && sudo systemctl restart crypto_hft.service'
alias sglog='journalctl -u crypto_hft.service -f -o cat'
alias sglog_nonoise="journalctl -u crypto_hft.service -f -o cat | rg --line-buffered -v 'Шум'"
```

## Настройка systemd сервиса

### 1. Создание unit файла

Создайте файл `/etc/systemd/system/crypto_hft.service`:

```ini
[Unit]
Description=Beast Bot v17.0 - Crypto HFT Trading Bot
After=network-online.target

[Service]
Type=simple
User=dz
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

**Важно:** 
- Замените `User=dz` на вашего пользователя
- `Environment="USE_WEBSOCKET=1"` - явно включает WebSocket режим
- `EnvironmentFile=-/opt/crypto_hft/.env` - загружает переменные из .env (префикс `-` делает файл опциональным)

### 2. Активация сервиса

```bash
# Перезагрузить конфигурацию systemd
sudo systemctl daemon-reload

# Включить автозапуск
sudo systemctl enable crypto_hft.service

# Запустить сервис
sudo systemctl start crypto_hft.service

# Проверить статус
sudo systemctl status crypto_hft.service
```

### 3. Проверка режима работы

После запуска проверьте логи:

```bash
# Просмотр логов
sudo journalctl -u crypto_hft.service -f

# Должно быть:
# 🚀 Beast Bot v17.0 Started...
# 📡 Режим: WebSocket
```

Или через Telegram команду `/status` - должно показать "Режим: WebSocket".

## Обновление на сервере

### Полная процедура обновления

```bash
# 1. Остановить сервис
sudo systemctl stop crypto_hft.service

# 2. Создать резервную копию (опционально)
cd /opt/crypto_hft
cp bot_storage.sqlite bot_storage.sqlite.backup.$(date +%Y%m%d_%H%M%S)

# 3. Получить обновления
git pull --rebase origin main

# 4. Обновить зависимости (если requirements.txt изменился)
source venv/bin/activate
pip install -r requirements.txt --upgrade

# 5. Проверить установку websockets (для WebSocket режима)
pip show websockets || pip install websockets

# 6. Проверить конфигурацию systemd (если нужно)
sudo systemctl daemon-reload

# 7. Запустить сервис
sudo systemctl start crypto_hft.service

# 8. Проверить статус
sudo systemctl status crypto_hft.service
```

### Использование алиаса sgupdate

```bash
# Просто выполните:
sgupdate

# Это выполнит:
# - git pull --rebase origin main
# - sudo systemctl restart crypto_hft.service
```

## Решение проблем

### Ошибка "No module named 'websockets'"

**Причина:** Библиотека `websockets` не установлена в виртуальном окружении, которое использует systemd.

**Решение:**

```bash
cd /opt/crypto_hft

# ВАЖНО: Используйте полный путь к pip из venv, чтобы установить в правильное окружение
/opt/crypto_hft/venv/bin/pip install websockets

# Или установить все зависимости заново
/opt/crypto_hft/venv/bin/pip install -r requirements.txt

# Проверить установку (используя Python из venv)
/opt/crypto_hft/venv/bin/python -c "import websockets; print('OK')"

# Проверить, что systemd использует правильный Python
sudo systemctl show crypto_hft.service | grep ExecStart
```

**Альтернативный способ (если venv активирован):**

```bash
cd /opt/crypto_hft
source venv/bin/activate
pip install websockets
pip install -r requirements.txt  # Установить все зависимости
deactivate
```

После установки перезапустите сервис:
```bash
sudo systemctl restart crypto_hft.service
```

**Проверка после установки:**

```bash
# Проверить логи
sudo journalctl -u crypto_hft.service -n 20

# Должно быть без ошибки "No module named 'websockets'"
```

### Бот запускается в REST режиме вместо WebSocket

**Причина:** Переменная `USE_WEBSOCKET` не передается в systemd сервис.

**Решение:**

1. Проверьте unit файл - должна быть строка:
   ```ini
   Environment="USE_WEBSOCKET=1"
   ```

2. Или добавьте в `.env` файл:
   ```bash
   echo "USE_WEBSOCKET=1" >> /opt/crypto_hft/.env
   ```

3. После изменения unit файла:
   ```bash
   sudo systemctl daemon-reload
   sudo systemctl restart crypto_hft.service
   ```

### Проверка переменных окружения

```bash
# Проверить, какие переменные видит systemd
sudo systemctl show crypto_hft.service | grep Environment
```

### Просмотр логов

```bash
# Все логи
sglog

# Без шума
sglog_nonoise

# Последние 100 строк
sudo journalctl -u crypto_hft.service -n 100

# Логи с определенного времени
sudo journalctl -u crypto_hft.service --since "1 hour ago"
```

## Мониторинг

### Healthcheck

```bash
cd /opt/crypto_hft
source venv/bin/activate
python healthcheck.py
```

Возвращает:
- `0` - бот работает нормально
- `1` - бот не отвечает (heartbeat старше 60 сек)
- `2` - ошибка подключения к БД

### Telegram команды

- `/status` - статус бота и режим работы
- `/stats` - статистика сигналов и сделок
- `/positions` - открытые позиции

## Автоматический перезапуск при сбоях

Systemd автоматически перезапускает сервис при сбоях благодаря:
```ini
Restart=always
RestartSec=5
```

Это означает, что сервис будет перезапущен через 5 секунд после любого сбоя.

