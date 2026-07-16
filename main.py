"""
Beast Bot v17.0 - Точка входа.
Поддерживает REST (v16) и WebSocket (v17) режимы.
"""

import asyncio

from colorama import Fore, Style

import config
from core.engine import TradingEngine
from core.logger import print
from storage import Storage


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
                print(
                    f"{Fore.YELLOW}💡 Для использования PostgreSQL установите: pip install psycopg[binary]{Style.RESET_ALL}"
                )
            storage = Storage(config.DB_FILE)
        except Exception as e:
            if config.CONSOLE_LOG:
                print(f"{Fore.RED}❌ Не удалось подключиться к Postgres: {e}{Style.RESET_ALL}")
                print(f"{Fore.YELLOW}⚠️ Переключаюсь на SQLite.{Style.RESET_ALL}")
            storage = Storage(config.DB_FILE)
    else:
        storage = Storage(config.DB_FILE)

    # Полный сброс статистики (сигналы + сделки) при необходимости
    if getattr(config, "RESET_STATS_ON_START", False):
        storage.reset_stats()
        if config.CONSOLE_LOG:
            print(f"{Fore.YELLOW}ℹ️ Статистика сигналов/сделок обнулена при старте{Style.RESET_ALL}")
    # Чистка только сигналов при старте (сделки сохраняем для анализа).
    # Сигналы для анализа не нужны и быстро раздувают БД.
    elif getattr(config, "CLEAR_SIGNALS_ON_START", True):
        storage.reset_signals()
        if config.CONSOLE_LOG:
            print(f"{Fore.YELLOW}ℹ️ История сигналов очищена при старте (сделки сохранены){Style.RESET_ALL}")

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
