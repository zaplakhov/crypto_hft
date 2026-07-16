.PHONY: start stop restart status logs help clean-stats

# Управление ботом Crypro HFT в фоне через PID-файл.
PYTHON := venv/bin/python
PIDFILE := bot.pid
LOGFILE := bot.log

help:
	@echo "make start    — запустить бота в фоне (лог в $(LOGFILE))"
	@echo "make stop     — остановить бота"
	@echo "make restart  — перезапустить"
	@echo "make status   — состояние процесса"
	@echo "make logs     — следить за логом (tail -f)"
	@echo "make clean-stats — полный сброс статистики (signals + trades!) в БД"

start:
	@if [ -f $(PIDFILE) ] && kill -0 `cat $(PIDFILE)` 2>/dev/null; then \
		echo "⚠️  Бот уже запущен (PID `cat $(PIDFILE)`)"; \
	else \
		nohup $(PYTHON) main.py >> $(LOGFILE) 2>&1 & echo $$! > $(PIDFILE); \
		echo "🚀 Бот запущен (PID `cat $(PIDFILE)`), лог: $(LOGFILE)"; \
	fi

stop:
	@if [ -f $(PIDFILE) ] && kill -0 `cat $(PIDFILE)` 2>/dev/null; then \
		kill `cat $(PIDFILE)` && rm -f $(PIDFILE); \
		echo "🛑 Бот остановлен"; \
	else \
		echo "ℹ️  Бот не запущен"; rm -f $(PIDFILE); \
	fi

restart: stop
	@sleep 1
	@$(MAKE) start

status:
	@if [ -f $(PIDFILE) ] && kill -0 `cat $(PIDFILE)` 2>/dev/null; then \
		echo "✅ Бот работает (PID `cat $(PIDFILE)`)"; \
	else \
		echo "⛔ Бот не запущен"; \
	fi

logs:
	@tail -f $(LOGFILE)

clean-stats:
	@$(PYTHON) -c "import config; \
from storage_pg import PGStorage; from storage import Storage; \
s = PGStorage(config) if getattr(config,'USE_POSTGRES',False) else Storage(config.DB_FILE); \
s.reset_stats(); print('🧹 Статистика полностью очищена (signals + trades)')"
