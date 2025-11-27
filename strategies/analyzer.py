"""
Technical Analysis индикаторы (RSI, ATR, EMA).
Портировано из main.py ManualTA.
"""
import pandas as pd
import numpy as np


class ManualTA:
    """Технические индикаторы для анализа."""
    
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

