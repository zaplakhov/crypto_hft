import asyncio
import ccxt.async_support as ccxt
import os
from dotenv import load_dotenv
import time

load_dotenv()

async def check_raw_market():
    print("🔌 Подключаюсь к Bybit Mainnet напрямую...")
    
    exchange = ccxt.bybit({
        'enableRateLimit': True,
    })

    try:
        # 1. Делаем первый снимок
        print("📸 Снимок 1 (Замеряем объем)...")
        tickers1 = await exchange.fetch_tickers()
        
        print("⏳ Ждем 5 секунд (чтобы накопить разницу)...")
        await asyncio.sleep(5)
        
        # 2. Делаем второй снимок
        print("📸 Снимок 2 (Сравниваем)...")
        tickers2 = await exchange.fetch_tickers()
        
        results = []
        
        print("\n📊 АНАЛИЗ ИЗМЕНЕНИЙ ЗА 5 СЕКУНД:")
        print(f"{'SYMBOL':<15} | {'VOL DELTA ($)':<15} | {'STATUS'}")
        print("-" * 50)

        for symbol in tickers1:
            if '/USDT' not in symbol: continue
            
            vol1 = tickers1[symbol]['quoteVolume']
            vol2 = tickers2[symbol]['quoteVolume']
            
            # Если данных нет - пропускаем
            if vol1 is None or vol2 is None: continue
            
            delta = vol2 - vol1
            
            # Сохраняем все результаты, кроме нулевых
            if delta != 0:
                results.append((symbol, delta))

        # Сортируем по убыванию (сначала самые большие плюсы)
        results.sort(key=lambda x: x[1], reverse=True)

        # Выводим ТОП-10 растущих
        print("TOP 10 GROWING (Растущий объем):")
        for r in results[:10]:
            print(f"{r[0]:<15} | +${r[1]:<14,.0f} | 🟢 INFLOW")

        print("\nTOP 5 DYING (Падающий объем - почему бот их не видит):")
        # Выводим ТОП-5 падающих (с конца списка)
        for r in results[-5:]:
            print(f"{r[0]:<15} | ${r[1]:<15,.0f} | 🔴 OUTFLOW (Rolling Window)")

    finally:
        await exchange.close()

if __name__ == "__main__":
    asyncio.run(check_raw_market())