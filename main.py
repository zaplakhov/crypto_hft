"""
Beast Bot v17.0 - Точка входа.
Поддерживает REST (v16) и WebSocket (v17) режимы.
"""
import asyncio
import config
from storage import Storage
from core.engine import TradingEngine
from colorama import Fore, Style
from core.logger import print


def main():
    """Главная функция запуска бота."""
    # Инициализация storage
    if getattr(config, "USE_POSTGRES", False):
        try:
            from storage_pg import PGStorage
            storage = PGStorage(config)
            if config.CONSOLE_LOG:
                print(f"{Fore.GREEN}ℹ️ Используется PostgreSQL storage{Style.RESET_ALL}")
        except ImportError:
            # Автоматически переключаемся на SQLite если psycopg не установлен
            if config.CONSOLE_LOG:
                print(f"{Fore.YELLOW}⚠️ Модуль psycopg не установлен. Переключаюсь на SQLite.{Style.RESET_ALL}")
                print(f"{Fore.YELLOW}💡 Для использования PostgreSQL установите: pip install psycopg[binary]{Style.RESET_ALL}")
            storage = Storage(config.DB_FILE)
        except Exception as e:
            if config.CONSOLE_LOG:
                print(f"{Fore.RED}❌ Не удалось подключиться к Postgres: {e}{Style.RESET_ALL}")
                print(f"{Fore.YELLOW}⚠️ Переключаюсь на SQLite.{Style.RESET_ALL}")
            storage = Storage(config.DB_FILE)
    else:
        storage = Storage(config.DB_FILE)
    
    # Сброс статистики при необходимости
    if getattr(config, "RESET_STATS_ON_START", False):
        storage.reset_stats()
        if config.CONSOLE_LOG:
            print(f"{Fore.YELLOW}ℹ️ Статистика сигналов/сделок обнулена при старте{Style.RESET_ALL}")
    
    # Создание и запуск движка
    engine = TradingEngine(storage)
    
    try:
        asyncio.run(engine.run())
    except KeyboardInterrupt:
        print(f"\n{Fore.YELLOW}⚠️ Остановка бота...{Style.RESET_ALL}")
    finally:
        asyncio.run(engine.close())


if __name__ == "__main__":
    main()
