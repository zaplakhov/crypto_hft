import asyncio
import os
import aiohttp
import ccxt.async_support as ccxt
import pandas as pd
import numpy as np
import time
import csv
import json
import config
from datetime import datetime
from colorama import Fore, Style, init

init(autoreset=True)

# --- 1. NOTIFIER ---
class TelegramNotifier:
    def __init__(self):
        self.token = config.TG_BOT_TOKEN
        self.chat_id = config.TG_CHAT_ID
        self.base_url = f"https://api.telegram.org/bot{self.token}/sendMessage"

    async def send_alert(self, message):
        if not self.token: return
        payload = {'chat_id': self.chat_id, 'text': message, 'parse_mode': 'HTML', 'disable_web_page_preview': True}
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(self.base_url, json=payload) as response: pass
        except Exception: pass

# --- 2. TA ---
class ManualTA:
    @staticmethod
    def calculate_rsi(series, period=14):
        delta = series.diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
        rs = gain / loss
        rsi = 100 - (100 / (1 + rs))
        return rsi.fillna(50)

    @staticmethod
    def calculate_atr(df, period=14):
        high_low = df['high'] - df['low']
        high_close = np.abs(df['high'] - df['close'].shift())
        low_close = np.abs(df['low'] - df['close'].shift())
        ranges = pd.concat([high_low, high_close, low_close], axis=1)
        return np.max(ranges, axis=1).rolling(window=period).mean().fillna(0)

    @staticmethod
    def calculate_ema(series, span):
        return series.ewm(span=span, adjust=False).mean()

# --- 3. SUPPLY ---
class SupplyMonitor:
    def __init__(self):
        self.file = config.SUPPLY_FILE
        self.data = self._load_data()
        self.id_map = {
            'WIF': 'dogwifhat', 'RNDR': 'render-token', 'MNT': 'mantle', 'PEPE': 'pepe',
            'BONK': 'bonk', 'FLOKI': 'floki', 'SHIB': 'shiba-inu', 'DOGE': 'dogecoin',
            'ARB': 'arbitrum', 'OP': 'optimism', 'SUI': 'sui', 'APT': 'aptos',
        }

    def _load_data(self):
        if os.path.exists(self.file):
            try:
                with open(self.file, 'r') as f: return json.load(f)
            except: return {}
        return {}

    def _save_data(self):
        with open(self.file, 'w') as f:
            json.dump(self.data, f, indent=4)

    def get_cg_id(self, symbol):
        clean_symbol = symbol.split('/')[0]
        return self.id_map.get(clean_symbol, clean_symbol.lower())

    async def check_inflation(self, symbol):
        if not config.CHECK_SUPPLY: return True, "Disabled"
        if config.TESTNET_MODE: return True, "Testnet Skip"
        
        cg_id = self.get_cg_id(symbol)
        url = f"https://api.coingecko.com/api/v3/coins/{cg_id}?localization=false&tickers=false&market_data=true&community_data=false&developer_data=false"
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, timeout=5) as response:
                    if response.status != 200: return True, "CG Error"
                    data = await response.json()
                    if 'market_data' not in data or 'circulating_supply' not in data['market_data']: return True, "No Data"
                    
                    current_supply = data['market_data']['circulating_supply']
                    if not current_supply: return True, "Zero Supply"
                    
                    clean_symbol = symbol.split(':')[0]
                    last_check = self.data.get(clean_symbol)
                    result = True
                    msg = "OK"

                    if last_check:
                        if (time.time() - last_check['timestamp']) > 43200: 
                            supply_change_pct = ((current_supply - last_check['supply']) / last_check['supply']) * 100
                            if supply_change_pct > config.MAX_SUPPLY_INFLATION:
                                result = False
                                msg = f"INFLATION +{supply_change_pct:.2f}%"
                                if config.CONSOLE_LOG:
                                    print(f"{Fore.RED}🚫 {clean_symbol} Supply Spike: {last_check['supply']:,.0f} -> {current_supply:,.0f}{Style.RESET_ALL}")
                            else:
                                self.data[clean_symbol] = {'supply': current_supply, 'timestamp': time.time()}
                                self._save_data()
                    else:
                        self.data[clean_symbol] = {'supply': current_supply, 'timestamp': time.time()}
                        self._save_data()

                    return result, msg
        except Exception: return True, "Check Error"

# --- 4. MICROSTRUCTURE ---
class MarketMicrostructure:
    def __init__(self, exchange):
        self.exchange = exchange
    
    async def check_depth_and_spread(self, symbol):
        if not config.CHECK_SPREAD and not config.CHECK_ORDERBOOK:
            return 2.0, 100000, 0.01 

        try:
            ob = await self.exchange.fetch_order_book(symbol, limit=config.ORDERBOOK_DEPTH)
            if not ob['bids'] or not ob['asks']: return 0, 0, 999 
            best_bid = ob['bids'][0][0]
            best_ask = ob['asks'][0][0]
            spread_pct = ((best_ask - best_bid) / best_ask) * 100
            bids_vol = sum([x[1] for x in ob['bids']])
            asks_vol = sum([x[1] for x in ob['asks']])
            ratio = bids_vol / asks_vol if asks_vol > 0 else 0
            return ratio, bids_vol, spread_pct
        except Exception: return 0, 0, 999

# --- 5. RISK ---
class RiskManager:
    @staticmethod
    def check_scam_protection(percentage, spread):
        if config.CHECK_PUMP and percentage > config.MAX_PUMP_PERCENT: 
            return False, f"Pumped (+{percentage}%)"
        if config.CHECK_SPREAD and spread > config.MAX_SPREAD_PERCENT: 
            return False, f"Spread ({spread:.2f}%)"
        return True, "OK"

    @staticmethod
    def calculate_trade_plan(price, atr):
        stop_loss = price - (atr * config.ATR_MULTIPLIER)
        take_profit = price + (atr * config.ATR_MULTIPLIER * 1.5) 
        risk_pct = ((price - stop_loss) / price) * 100
        return {'stop_loss': stop_loss, 'take_profit': take_profit, 'risk_pct': risk_pct}

# --- 6. EXECUTION ---
class ExecutionEngine:
    def __init__(self, exchange, notifier):
        self.exchange = exchange
        self.notifier = notifier
        self.paper_positions = {} 
        self.chart_base = "https://www.bybit.com/trade/usdt/"

    def build_chart_link(self, symbol):
        base = symbol.split('/')[0].replace('.', '')
        return f"{self.chart_base}{base.lower()}usdt"

    async def execute_trade(self, symbol, plan, current_price):
        if config.PAPER_TRADING:
            if len(self.paper_positions) >= config.MAX_OPEN_POSITIONS:
                if config.CONSOLE_LOG: print(f"{Fore.YELLOW}⚠️ Max Paper positions reached{Style.RESET_ALL}")
                return False
            
            self.paper_positions[symbol] = {
                'entry': current_price,
                'tp': plan['take_profit'],
                'sl': plan['stop_loss'],
                'start_time': time.time(),
                'symbol': symbol
            }
            
            if config.CONSOLE_LOG:
                print(f"{Fore.MAGENTA}📝 Бумажная покупка: {symbol} @ {current_price}{Style.RESET_ALL}")
            
            pair_label = symbol.split(':')[0]
            chart_link = self.build_chart_link(symbol)
            msg = (
                f"📝 <b>Открыт paper-сделка: {pair_label}</b>\n"
                f"🔹 Вход: {current_price}\n"
                f"🛡 SL: {plan['stop_loss']:.4f}\n"
                f"🎯 TP: {plan['take_profit']:.4f}\n"
                f"📈 График: {chart_link}\n"
                f"<i>Данные рынка реальные, деньги виртуальные.</i>"
            )
            await self.notifier.send_alert(msg)
            return True
        else:
            return False

    async def monitor_paper_positions(self, tickers):
        if not self.paper_positions: return

        for symbol in list(self.paper_positions.keys()):
            if symbol not in tickers: continue
            
            pos = self.paper_positions[symbol]
            current_price = tickers[symbol]['last']
            result = None
            pnl_percent = 0.0
            
            if current_price >= pos['tp']:
                result = "✅ WIN (TP)"
                pnl_percent = ((pos['tp'] - pos['entry']) / pos['entry']) * 100
            elif current_price <= pos['sl']:
                result = "❌ LOSS (SL)"
                pnl_percent = ((pos['sl'] - pos['entry']) / pos['entry']) * 100
            
            if result:
                duration = int(time.time() - pos['start_time'])
                if config.CONSOLE_LOG:
                    color = Fore.GREEN if "WIN" in result else Fore.RED
                    print(f"\n{color}{result} {symbol}: {pnl_percent:.2f}% ({duration}s){Style.RESET_ALL}")
                
                msg = (
                    f"<b>{result} CLOSED: {symbol.split(':')[0]}</b>\n"
                    f"💵 PnL: <b>{pnl_percent:.2f}%</b>\n"
                    f"⏱ Duration: {duration}s\n"
                    f"🚪 Exit: {current_price}"
                )
                await self.notifier.send_alert(msg)
                
                with open(config.TRADES_FILE, 'a', newline='') as f:
                    csv.writer(f).writerow([datetime.now().strftime("%H:%M:%S"), symbol, result, pos['entry'], current_price, f"{pnl_percent:.2f}%"])
                
                del self.paper_positions[symbol]

# --- 7. MAIN BOT ---
class TradingBot:
    def __init__(self):
        if not config.BYBIT_API_KEY:
            print(f"{Fore.RED}❌ ERROR: Ключи Mainnet не найдены!{Style.RESET_ALL}")
            exit()
        self.exchange = ccxt.bybit({
            'apiKey': config.BYBIT_API_KEY, 
            'secret': config.BYBIT_SECRET,
            'enableRateLimit': True, 
            'options': {'defaultType': 'swap'}
        })
        
        if config.TESTNET_MODE:
            self.exchange.set_sandbox_mode(True) 
        
        self.previous_volumes = {}
        self.previous_prices = {}
        self.dynamic_blacklist = {} 
        self.last_alert_time = {}
        self.notifier = TelegramNotifier()
        self.microstructure = MarketMicrostructure(self.exchange)
        self.executor = ExecutionEngine(self.exchange, self.notifier)
        self.supply_monitor = SupplyMonitor()
        
        if not os.path.exists(config.TRADES_FILE):
            with open(config.TRADES_FILE, 'w', newline='') as f:
                csv.writer(f).writerow(['Time', 'Symbol', 'Result', 'Entry', 'Exit', 'PnL'])

    async def check_global_trend(self, symbol):
        if not config.CHECK_TREND: return True, 0
        try:
            candles_1h = await self.exchange.fetch_ohlcv(symbol, timeframe=config.TREND_TIMEFRAME, limit=300)
            if not candles_1h: return False, 0
            df_1h = pd.DataFrame(candles_1h, columns=['time', 'open', 'high', 'low', 'close', 'volume'])
            ema_200 = ManualTA.calculate_ema(df_1h['close'], span=config.EMA_PERIOD).iloc[-1]
            return (df_1h['close'].iloc[-1] > ema_200), ema_200
        except Exception: return True, 0 

    async def analyze_full_context(self, symbol, percentage):
        if symbol in self.dynamic_blacklist:
            if time.time() < self.dynamic_blacklist[symbol]: return None, "In Penalty Box"
            else: del self.dynamic_blacklist[symbol]

        ob_ratio, bids_vol, spread = await self.microstructure.check_depth_and_spread(symbol)
        is_safe, reason = RiskManager.check_scam_protection(percentage, spread)
        if not is_safe: return None, reason

        if config.CHECK_ORDERBOOK and ob_ratio < config.IMBALANCE_THRESHOLD:
            return None, f"OB Bearish ({ob_ratio:.2f})"

        is_trend_ok, ema_val = await self.check_global_trend(symbol)
        if not is_trend_ok: return None, f"Below EMA200"

        candles = await self.exchange.fetch_ohlcv(symbol, timeframe=config.TIMEFRAME, limit=config.LOOKBACK_CANDLES)
        if not candles: return None, "No Data"
        df = pd.DataFrame(candles, columns=['time', 'open', 'high', 'low', 'close', 'volume'])
        
        rsi = ManualTA.calculate_rsi(df['close']).iloc[-1]
        atr = ManualTA.calculate_atr(df).iloc[-1]
        price = df['close'].iloc[-1]
        
        if config.CHECK_RSI and rsi > config.RSI_LIMIT: return None, f"RSI Overheated"

        is_supply_safe, supply_msg = await self.supply_monitor.check_inflation(symbol)
        if not is_supply_safe: return None, supply_msg

        return {
            'price': price, 'rsi': rsi, 'atr': atr,
            'ob_ratio': ob_ratio, 'spread': spread,
            'plan': RiskManager.calculate_trade_plan(price, atr)
        }, "OK"

    async def detect_anomalies(self, tickers):
        current_ts = time.time()
        
        # --- ДАШБОРД ---
        valid_coins = sum(1 for v in tickers.values() if v['quoteVolume'] > config.MIN_24H_VOLUME)
        btc_price = tickers.get('BTC/USDT:USDT', {}).get('last', 0)
        
        if not config.CONSOLE_LOG:
            time_now = datetime.now().strftime("%H:%M:%S")
            print(f"\r[{time_now}] 🔍 Scan: {len(tickers)} pairs | Valid: {valid_coins}...", end="")
        else:
            time_now = datetime.now().strftime("%H:%M:%S")
            header = (
                f"\n--- ⏳ ЦИКЛ {time_now} --- "
                f"BTC: ${btc_price:,.0f} | Проходит объемный фильтр: {valid_coins} | Открытых бумаг: {len(self.executor.paper_positions)}"
            )
            print(f"{Fore.LIGHTBLACK_EX}{header}{Style.RESET_ALL}")

        for symbol, data in tickers.items():
            current_vol = data['quoteVolume']
            current_price = data['last']
            percentage = data.get('percentage', 0)
            
            if symbol not in self.previous_volumes:
                self.previous_volumes[symbol] = current_vol
                self.previous_prices[symbol] = current_price
                continue

            vol_delta = current_vol - self.previous_volumes[symbol]
            
            prev_price = self.previous_prices[symbol]
            price_delta_percent = 0
            if prev_price > 0:
                price_delta_percent = ((current_price - prev_price) / prev_price) * 100

            # --- ТРИГГЕРЫ (ДЛЯ СИГНАЛА) ---
            # Для сигнала нам по-прежнему нужен ПРИТОК (vol_delta > 0) или Скачок цены
            is_volume_spike = (vol_delta > config.SPIKE_THRESHOLD_USDT)
            target_price_jump = getattr(config, 'PRICE_JUMP_PERCENT', 0.2)
            is_price_spike = (price_delta_percent > target_price_jump)

            # --- ВИЗУАЛИЗАЦИЯ (ДЛЯ ГЛАЗ) ---
            if config.CONSOLE_LOG:
                # Показываем активность, если модуль изменения объема значительный
                # ИЛИ если цена дернулась (даже чуть-чуть)
                # abs(vol_delta) позволяет видеть и ОТТОК денег (красный шум)
                if (abs(vol_delta) > (config.SPIKE_THRESHOLD_USDT * 0.1)) or (abs(price_delta_percent) > 0.05):
                    
                    # Если это НЕ полноценный сигнал, выводим как шум
                    if not ((is_volume_spike or is_price_spike) and percentage > 0):
                        if vol_delta < 0:
                            # Отток денег (уходит объем)
                            print(f"{Fore.LIGHTBLACK_EX}   Отток:   {symbol:<10} | Объем: -${abs(vol_delta):,.0f} | Изм. цены: {percentage:.2f}%{Style.RESET_ALL}")
                        else:
                            # Приток, но слабый (или цена падает)
                            color = Fore.RED if percentage < 0 else Fore.BLACK + Style.BRIGHT
                            print(f"{color}   Шум:     {symbol:<10} | Объем: +${vol_delta:,.0f} | Прыжок: {price_delta_percent:.2f}% | Изм. цены: {percentage:.2f}%{Style.RESET_ALL}")

            # --- ОБРАБОТКА СИГНАЛА ---
            if (is_volume_spike or is_price_spike) and percentage > 0:
                last_alert = self.last_alert_time.get(symbol, 0)
                cooldown_seconds = getattr(config, "COOLDOWN_SECONDS", getattr(config, "COOLDOWN_MINUTES", 0) * 60)
                if current_ts - last_alert > cooldown_seconds:
                    if config.CONSOLE_LOG:
                        trigger_msg = "VOL" if is_volume_spike else "PRICE"
                        if is_volume_spike and is_price_spike: trigger_msg = "COMBO"
                        print(f"{Fore.CYAN}⚡ Триггер ({trigger_msg}): {symbol:<10} | Прирост объема: ${vol_delta:,.0f} | Прыжок цены: {price_delta_percent:.2f}%{Style.RESET_ALL}")
                    
                    context, reason = await self.analyze_full_context(symbol, percentage)
                    
                    if context:
                        if config.CONSOLE_LOG: print(f"{Fore.GREEN}   >>> ✅ Сигнал принят, готовим сделку{Style.RESET_ALL}")
                        success = await self.executor.execute_trade(symbol, context['plan'], context['price'])
                        if success:
                            self.dynamic_blacklist[symbol] = time.time() + (config.COOLDOWN_MINUTES * 60)
                            self.last_alert_time[symbol] = current_ts
                            with open(config.TRADES_FILE, 'a', newline='') as f:
                                csv.writer(f).writerow([datetime.now().strftime("%H:%M:%S"), symbol, context['price'], f"{context['rsi']:.1f}", f"{context['ob_ratio']:.2f}"])
                    else:
                        if config.CONSOLE_LOG and "Penalty" not in reason:
                            print(f"{Fore.YELLOW}   >>> 🚫 Отказ по фильтрам: {reason}{Style.RESET_ALL}")

            self.previous_volumes[symbol] = current_vol
            self.previous_prices[symbol] = current_price

    async def run(self):
        print(f"\n{Fore.GREEN}🚀 Beast Bot v16.0 (Fix: Rolling Window Logic) Started...{Style.RESET_ALL}")
        await self.notifier.send_alert(f"🤖 <b>Bot v16.0</b>\nLogic: Fixed.")
        
        while True:
            try:
                tickers = await self.exchange.fetch_tickers()
                await self.executor.monitor_paper_positions(tickers)
                await self.detect_anomalies(tickers) # targets фильтруются внутри
            except Exception as e:
                if config.CONSOLE_LOG:
                    print(f"{Fore.RED}⚠️ Ошибка цикла: {e}{Style.RESET_ALL}")
            await asyncio.sleep(config.POLL_INTERVAL)

    async def close(self):
        await self.exchange.close()

if __name__ == "__main__":
    bot = TradingBot()
    try:
        asyncio.run(bot.run())
    except KeyboardInterrupt:
        pass
    finally:
        asyncio.run(bot.close())
