"""
Signal Processing - логика принятия решений и фильтры.
Портировано из main.py analyze_full_context и check_global_trend.
"""
import os
import json
import time
import aiohttp
import pandas as pd
import config
from typing import Dict, Optional, Tuple
from strategies.analyzer import ManualTA
from core.risk_manager import RiskManager
from data.orderbook import OrderBookManager


class SupplyMonitor:
    """Мониторинг инфляции токенов через CoinGecko."""
    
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
                with open(self.file, 'r') as f: 
                    return json.load(f)
            except: 
                return {}
        return {}

    def _save_data(self):
        with open(self.file, 'w') as f:
            json.dump(self.data, f, indent=4)

    def get_cg_id(self, symbol):
        clean_symbol = symbol.split('/')[0]
        return self.id_map.get(clean_symbol, clean_symbol.lower())

    async def check_inflation(self, symbol):
        """Проверить инфляцию токена."""
        if not config.CHECK_SUPPLY: 
            return True, "Disabled"
        if config.TESTNET_MODE: 
            return True, "Testnet Skip"
        
        cg_id = self.get_cg_id(symbol)
        url = f"https://api.coingecko.com/api/v3/coins/{cg_id}?localization=false&tickers=false&market_data=true&community_data=false&developer_data=false"
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, timeout=5) as response:
                    if response.status != 200: 
                        return True, "CG Error"
                    data = await response.json()
                    if 'market_data' not in data or 'circulating_supply' not in data['market_data']: 
                        return True, "No Data"
                    
                    current_supply = data['market_data']['circulating_supply']
                    if not current_supply: 
                        return True, "Zero Supply"
                    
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
                                    from colorama import Fore, Style
                                    from core.logger import print
                                    print(f"{Fore.RED}🚫 {clean_symbol} Supply Spike: {last_check['supply']:,.0f} -> {current_supply:,.0f}{Style.RESET_ALL}")
                            else:
                                self.data[clean_symbol] = {'supply': current_supply, 'timestamp': time.time()}
                                self._save_data()
                    else:
                        self.data[clean_symbol] = {'supply': current_supply, 'timestamp': time.time()}
                        self._save_data()

                    return result, msg
        except Exception: 
            return True, "Check Error"


class MarketMicrostructure:
    """Анализ микроструктуры рынка (стакан, спред)."""
    
    def __init__(self, exchange=None, orderbook_manager: Optional[OrderBookManager] = None):
        self.exchange = exchange
        self.orderbook_manager = orderbook_manager
    
    async def check_depth_and_spread(self, symbol):
        """
        Проверить глубину стакана и спред.
        
        Returns:
            tuple: (ob_ratio, bids_vol, spread_pct)
        """
        if not config.CHECK_SPREAD and not config.CHECK_ORDERBOOK:
            return 2.0, 100000, 0.01 

        # Использовать OrderBookManager если доступен (WebSocket режим)
        if self.orderbook_manager:
            ob_ratio = self.orderbook_manager.get_bid_ask_ratio(symbol)
            spread = self.orderbook_manager.get_spread(symbol)
            
            if ob_ratio is None or spread is None:
                return 0, 0, 999
            
            ob = self.orderbook_manager.get_or_create(symbol)
            bids_vol = ob.get_total_bid_volume()
            
            return ob_ratio, bids_vol, spread

        # Fallback на REST API через exchange
        if self.exchange:
            try:
                ob = await self.exchange.fetch_order_book(symbol, limit=config.ORDERBOOK_DEPTH)
                if not ob['bids'] or not ob['asks']: 
                    return 0, 0, 999 
                best_bid = ob['bids'][0][0]
                best_ask = ob['asks'][0][0]
                spread_pct = ((best_ask - best_bid) / best_ask) * 100
                bids_vol = sum([x[1] for x in ob['bids']])
                asks_vol = sum([x[1] for x in ob['asks']])
                ratio = bids_vol / asks_vol if asks_vol > 0 else 0
                return ratio, bids_vol, spread_pct
            except Exception: 
                return 0, 0, 999
        
        return 0, 0, 999


class SignalProcessor:
    """Обработка сигналов с применением всех фильтров."""
    
    def __init__(self, exchange, orderbook_manager: Optional[OrderBookManager] = None):
        self.exchange = exchange
        self.orderbook_manager = orderbook_manager
        self.microstructure = MarketMicrostructure(exchange, orderbook_manager)
        self.supply_monitor = SupplyMonitor()
    
    async def check_global_trend(self, symbol):
        """
        Проверить глобальный тренд через EMA200.
        
        Returns:
            tuple: (is_uptrend: bool, ema_value: float)
        """
        if not config.CHECK_TREND: 
            return True, 0
        try:
            candles_1h = await self.exchange.fetch_ohlcv(
                symbol,
                timeframe=config.TREND_TIMEFRAME,
                limit=300
            )
            if not candles_1h: 
                return False, 0
            df_1h = pd.DataFrame(
                candles_1h,
                columns=['time', 'open', 'high', 'low', 'close', 'volume']
            )
            ema_200 = ManualTA.calculate_ema(df_1h['close'], span=config.EMA_PERIOD).iloc[-1]
            return (df_1h['close'].iloc[-1] > ema_200), ema_200
        except Exception: 
            return True, 0
    
    async def analyze_full_context(self, symbol: str, percentage: float, 
                                   dynamic_blacklist: Optional[Dict] = None) -> Tuple[Optional[Dict], str]:
        """
        Полный анализ контекста для принятия решения о сделке.
        
        Args:
            symbol: Символ для анализа
            percentage: Изменение цены в процентах
            dynamic_blacklist: Словарь с временными метками блокировки символов
            
        Returns:
            tuple: (context_dict или None, reason: str)
        """
        # Проверка blacklist
        if dynamic_blacklist and symbol in dynamic_blacklist:
            if time.time() < dynamic_blacklist[symbol]:
                return None, "In Penalty Box"
            else:
                del dynamic_blacklist[symbol]

        # Проверка микроструктуры
        ob_ratio, bids_vol, spread = await self.microstructure.check_depth_and_spread(symbol)
        is_safe, reason = RiskManager.check_scam_protection(percentage, spread)
        if not is_safe: 
            return None, reason

        # Проверка дисбаланса стакана
        if config.CHECK_ORDERBOOK and ob_ratio < config.IMBALANCE_THRESHOLD:
            return None, f"OB Bearish ({ob_ratio:.2f})"

        # Проверка тренда
        is_trend_ok, ema_val = await self.check_global_trend(symbol)
        if not is_trend_ok: 
            return None, f"Below EMA200"

        # Получение свечей для TA
        candles = await self.exchange.fetch_ohlcv(
            symbol,
            timeframe=config.TIMEFRAME,
            limit=config.LOOKBACK_CANDLES
        )
        if not candles: 
            return None, "No Data"
        df = pd.DataFrame(candles, columns=['time', 'open', 'high', 'low', 'close', 'volume'])
        
        # Расчет индикаторов
        rsi = ManualTA.calculate_rsi(df['close']).iloc[-1]
        atr = ManualTA.calculate_atr(df).iloc[-1]
        price = df['close'].iloc[-1]
        
        # Проверка RSI
        if config.CHECK_RSI and rsi > config.RSI_LIMIT: 
            return None, f"RSI Overheated"

        # Проверка инфляции
        is_supply_safe, supply_msg = await self.supply_monitor.check_inflation(symbol)
        if not is_supply_safe: 
            return None, supply_msg

        # Расчет торгового плана
        plan = RiskManager.calculate_trade_plan(price, atr)

        return {
            'price': price,
            'rsi': rsi,
            'atr': atr,
            'ob_ratio': ob_ratio,
            'spread': spread,
            'plan': plan
        }, "OK"

