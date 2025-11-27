"""
Technical Analysis индикаторы (RSI, ATR, EMA).
Портировано из main.py ManualTA.
"""
import pandas as pd
import numpy as np
import time
from typing import Dict, List, Optional, Any


class ManualTA:
    """Технические индикаторы для анализа."""
    
    # Кеш для мульти-таймфреймных данных
    _mtf_cache: Dict[str, Dict[str, Any]] = {}
    _mtf_cache_ttl: int = 30  # TTL в секундах
    
    @staticmethod
    def calculate_rsi(series, period=14):
        """
        Рассчитать RSI (Relative Strength Index).
        
        Args:
            series: pandas Series с ценами
            period: Период RSI (по умолчанию 14)
            
        Returns:
            pandas Series с RSI значениями
        """
        delta = series.diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
        rs = gain / loss
        rsi = 100 - (100 / (1 + rs))
        return rsi.fillna(50)

    @staticmethod
    def calculate_atr(df, period=14):
        """
        Рассчитать ATR (Average True Range).
        
        Args:
            df: pandas DataFrame с колонками ['high', 'low', 'close']
            period: Период ATR (по умолчанию 14)
            
        Returns:
            pandas Series с ATR значениями
        """
        high_low = df['high'] - df['low']
        high_close = np.abs(df['high'] - df['close'].shift())
        low_close = np.abs(df['low'] - df['close'].shift())
        ranges = pd.concat([high_low, high_close, low_close], axis=1)
        return np.max(ranges, axis=1).rolling(window=period).mean().fillna(0)

    @staticmethod
    def calculate_ema(series, span):
        """
        Рассчитать EMA (Exponential Moving Average).
        
        Args:
            series: pandas Series с ценами
            span: Период EMA
            
        Returns:
            pandas Series с EMA значениями
        """
        return series.ewm(span=span, adjust=False).mean()
    
    @staticmethod
    async def get_indicators_mtf(exchange, symbol: str, timeframes: List[str], 
                                 indicators: List[str] = ['ema200', 'rsi', 'atr'],
                                 cache_ttl: Optional[int] = None) -> Dict[str, Dict[str, float]]:
        """
        Получить индикаторы по нескольким таймфреймам.
        
        Args:
            exchange: Exchange объект
            symbol: Символ для анализа
            timeframes: Список таймфреймов (например, ['1h', '4h', '1d'])
            indicators: Список индикаторов для расчета
            cache_ttl: TTL кеша в секундах (по умолчанию из класса)
            
        Returns:
            dict: {'1h': {'ema200': float, 'rsi': float, 'atr': float}, ...}
        """
        cache_ttl = cache_ttl or ManualTA._mtf_cache_ttl
        cache_key = f"{symbol}_{'_'.join(sorted(timeframes))}_{'_'.join(sorted(indicators))}"
        current_time = time.time()
        
        # Проверка кеша
        if cache_key in ManualTA._mtf_cache:
            cached_data = ManualTA._mtf_cache[cache_key]
            if current_time - cached_data.get('timestamp', 0) < cache_ttl:
                return cached_data.get('data', {})
        
        result = {}
        
        for tf in timeframes:
            try:
                candles = await exchange.fetch_ohlcv(symbol, timeframe=tf, limit=300)
                if not candles or len(candles) < 50:
                    continue
                
                df = pd.DataFrame(
                    candles,
                    columns=['time', 'open', 'high', 'low', 'close', 'volume']
                )
                
                tf_data = {}
                
                if 'ema200' in indicators:
                    ema_200 = ManualTA.calculate_ema(df['close'], span=200).iloc[-1]
                    if not pd.isna(ema_200):
                        tf_data['ema200'] = float(ema_200)
                
                if 'rsi' in indicators:
                    rsi = ManualTA.calculate_rsi(df['close'], period=14).iloc[-1]
                    if not pd.isna(rsi):
                        tf_data['rsi'] = float(rsi)
                
                if 'atr' in indicators:
                    atr = ManualTA.calculate_atr(df, period=14).iloc[-1]
                    if not pd.isna(atr):
                        tf_data['atr'] = float(atr)
                
                if tf_data:
                    result[tf] = tf_data
            except Exception:
                continue
        
        # Сохранение в кеш
        ManualTA._mtf_cache[cache_key] = {
            'data': result,
            'timestamp': current_time
        }
        
        # Очистка устаревших записей кеша
        ManualTA._clean_cache(current_time, cache_ttl)
        
        return result
    
    @staticmethod
    async def get_ema_mtf(exchange, symbol: str, timeframes: List[str], 
                          period: int = 200) -> Dict[str, float]:
        """
        Получить EMA по нескольким таймфреймам.
        
        Args:
            exchange: Exchange объект
            symbol: Символ для анализа
            timeframes: Список таймфреймов
            period: Период EMA
            
        Returns:
            dict: {'1h': float, '4h': float, ...}
        """
        indicators = await ManualTA.get_indicators_mtf(
            exchange, symbol, timeframes, indicators=['ema200']
        )
        
        result = {}
        for tf, data in indicators.items():
            if 'ema200' in data:
                result[tf] = data['ema200']
        
        return result
    
    @staticmethod
    async def get_rsi_mtf(exchange, symbol: str, timeframes: List[str], 
                          period: int = 14) -> Dict[str, float]:
        """
        Получить RSI по нескольким таймфреймам.
        
        Args:
            exchange: Exchange объект
            symbol: Символ для анализа
            timeframes: Список таймфреймов
            period: Период RSI
            
        Returns:
            dict: {'1h': float, '4h': float, ...}
        """
        indicators = await ManualTA.get_indicators_mtf(
            exchange, symbol, timeframes, indicators=['rsi']
        )
        
        result = {}
        for tf, data in indicators.items():
            if 'rsi' in data:
                result[tf] = data['rsi']
        
        return result
    
    @staticmethod
    async def get_atr_mtf(exchange, symbol: str, timeframes: List[str], 
                          period: int = 14) -> Dict[str, float]:
        """
        Получить ATR по нескольким таймфреймам.
        
        Args:
            exchange: Exchange объект
            symbol: Символ для анализа
            timeframes: Список таймфреймов
            period: Период ATR
            
        Returns:
            dict: {'1h': float, '4h': float, ...}
        """
        indicators = await ManualTA.get_indicators_mtf(
            exchange, symbol, timeframes, indicators=['atr']
        )
        
        result = {}
        for tf, data in indicators.items():
            if 'atr' in data:
                result[tf] = data['atr']
        
        return result
    
    @staticmethod
    def _clean_cache(current_time: float, cache_ttl: int):
        """Очистить устаревшие записи из кеша."""
        keys_to_remove = []
        for key, cached_data in ManualTA._mtf_cache.items():
            if current_time - cached_data.get('timestamp', 0) >= cache_ttl * 2:
                keys_to_remove.append(key)
        
        for key in keys_to_remove:
            del ManualTA._mtf_cache[key]

