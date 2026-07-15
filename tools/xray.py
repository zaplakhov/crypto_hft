"""
X-Ray Diagnostic Tool - диагностика фильтров для конкретного символа.
Проверяет все фильтры стратегии для заданного символа.
"""
import asyncio
import sys
import os

# Добавляем корневую директорию проекта в путь
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
from storage import Storage
from core.engine import TradingEngine
from strategies.signals import SignalProcessor
from colorama import Fore, Style
from core.logger import print

# Принудительно включаем логи для отладки
config.CONSOLE_LOG = True

async def run_xray():
    print(f"{Fore.CYAN}🩻 ЗАПУСК РЕНТГЕНА (X-RAY DIAGNOSTIC)...{Style.RESET_ALL}")
    print(f"Режим конфига: {'TESTNET' if config.TESTNET_MODE else 'MAINNET'}")
    print(f"Пороги: Spike=${config.SPIKE_THRESHOLD_USDT}, RSI={config.RSI_LIMIT}, EMA={config.EMA_PERIOD}")
    
    # Инициализируем storage и движок
    storage = Storage(config.DB_FILE)
    engine = TradingEngine(storage)
    
    # Выбираем популярную монету для теста, которая точно есть
    TARGET = 'DOGE/USDT:USDT' 
    # Эмулируем памп (как будто она выросла на 2% и объем зашел)
    FAKE_PERCENTAGE = 2.0 
    
    print(f"\n🔎 Анализируем: {TARGET}")
    
    try:
        # Инициализируем SignalProcessor
        signal_processor = SignalProcessor(engine.exchange)
        
        # 1. ПРОВЕРКА СВЯЗИ
        print(f"1. Получаем тикер... ", end="")
        tickers = await engine.exchange.fetch_tickers()
        if TARGET not in tickers:
            print(f"{Fore.RED}FAIL ❌ (Нет такой пары){Style.RESET_ALL}")
            return
        data = tickers[TARGET]
        print(f"{Fore.GREEN}OK ✅{Style.RESET_ALL} (Vol: ${data['quoteVolume']:,.0f})")

        # 2. ПРОВЕРКА ОБЪЕМА (Ручная)
        print(f"2. Фильтр объема (Min ${config.MIN_24H_VOLUME:,.0f})... ", end="")
        if data['quoteVolume'] > config.MIN_24H_VOLUME:
            print(f"{Fore.GREEN}OK ✅{Style.RESET_ALL}")
        else:
            print(f"{Fore.RED}FAIL ❌ (Объем слишком мал){Style.RESET_ALL}")

        # 3. МИКРОСТРУКТУРА (Стакан)
        print(f"3. Анализ стакана (Spread < {config.MAX_SPREAD_PERCENT}%)... ", end="")
        ob_ratio, bids, spread = await signal_processor.microstructure.check_depth_and_spread(TARGET)
        if spread < config.MAX_SPREAD_PERCENT:
             print(f"{Fore.GREEN}OK ✅ (Spread: {spread:.2f}%, Ratio: {ob_ratio:.2f}){Style.RESET_ALL}")
        else:
             print(f"{Fore.RED}FAIL ❌ (Spread {spread:.2f}% too high){Style.RESET_ALL}")

        # 4. ГЛОБАЛЬНЫЙ ТРЕНД
        print(f"4. Проверка Тренда (EMA {config.EMA_PERIOD} 1h)... ", end="")
        is_trend, ema_val = await signal_processor.check_global_trend(TARGET)
        current_price = data['last']
        if is_trend:
            print(f"{Fore.GREEN}OK ✅ (Price {current_price} > EMA {ema_val:.4f}){Style.RESET_ALL}")
        else:
            print(f"{Fore.RED}FAIL ❌ (Price {current_price} < EMA {ema_val:.4f} - DOWNTREND){Style.RESET_ALL}")

        # 5. ТЕХНИЧЕСКИЙ АНАЛИЗ (RSI)
        print(f"5. RSI & ATR... ", end="")
        print("skipped detailed check, running full analysis...")

        # 6. ПОЛНЫЙ ПРОГОН (Включая Supply Monitor)
        print(f"\n🚀 ЗАПУСК ФИНАЛЬНОГО АНАЛИЗА (analyze_full_context)...")
        context, reason = await signal_processor.analyze_full_context(TARGET, FAKE_PERCENTAGE, {})
        
        if context:
            print(f"\n{Fore.GREEN}🎉 ИТОГ: СИГНАЛ БЫЛ БЫ ПРИНЯТ!{Style.RESET_ALL}")
            print(f"План: {context['plan']}")
        else:
            print(f"\n{Fore.RED}💀 ИТОГ: СИГНАЛ ОТКЛОНЕН.{Style.RESET_ALL}")
            print(f"ПРИЧИНА ОТКАЗА: {Fore.YELLOW}{reason}{Style.RESET_ALL}")
            
            if "EMA" in reason:
                print("💡 Совет: Монета падает на часовике. Это защита от ловли ножей.")
            if "Spread" in reason:
                print("💡 Совет: Слишком большая разница цен покупки/продажи.")
            if "RSI" in reason:
                print("💡 Совет: Монета уже перегрета.")
            if "Testnet Skip" in reason:
                print("💡 Инфо: CoinGecko пропущен из-за тестнета.")
            if "Check Error" in reason or "CG Error" in reason:
                print("💡 Ошибка: Проблема с подключением к CoinGecko.")

    except Exception as e:
        print(f"\n❌ CRITICAL ERROR IN X-RAY: {e}")
        import traceback
        traceback.print_exc()
    finally:
        await engine.close()

if __name__ == "__main__":
    asyncio.run(run_xray())



