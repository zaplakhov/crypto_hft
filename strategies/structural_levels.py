"""
Structural Levels Detector - определение структурных уровней рынка.
Определяет swing highs/lows, уровни максимального объема, recent extremes.
"""
import pandas as pd
import numpy as np
from typing import Dict, List, Optional


class StructuralLevelsDetector:
    """
    Детектор структурных уровней рынка.
    Определяет swing highs/lows, уровни максимального объема, recent extremes.
    """
    
    @staticmethod
    def detect_swing_levels(df: pd.DataFrame, lookback: int = 50, swing_period: int = 3) -> Dict[str, List[float]]:
        """
        Найти swing highs и swing lows за последние N свечей.
        
        Args:
            df: DataFrame со свечами ['time', 'open', 'high', 'low', 'close', 'volume']
            lookback: Количество свечей для анализа
            swing_period: Период для определения swing (количество свечей до/после)
            
        Returns:
            dict: {
                'swing_highs': [float, ...],  # список swing highs
                'swing_lows': [float, ...]    # список swing lows
            }
        """
        if len(df) < swing_period * 2 + 1:
            return {'swing_highs': [], 'swing_lows': []}
        
        # Берем последние lookback свечей
        recent_df = df.tail(lookback) if len(df) > lookback else df
        
        swing_highs = []
        swing_lows = []
        
        # Ищем swing highs и swing lows
        for i in range(swing_period, len(recent_df) - swing_period):
            # Swing high: high текущей свечи выше всех предыдущих и следующих swing_period свечей
            current_high = recent_df.iloc[i]['high']
            prev_highs = recent_df.iloc[i-swing_period:i]['high'].values
            next_highs = recent_df.iloc[i+1:i+swing_period+1]['high'].values
            
            if len(prev_highs) > 0 and len(next_highs) > 0:
                if current_high > np.max(prev_highs) and current_high > np.max(next_highs):
                    swing_highs.append(float(current_high))
            
            # Swing low: low текущей свечи ниже всех предыдущих и следующих swing_period свечей
            current_low = recent_df.iloc[i]['low']
            prev_lows = recent_df.iloc[i-swing_period:i]['low'].values
            next_lows = recent_df.iloc[i+1:i+swing_period+1]['low'].values
            
            if len(prev_lows) > 0 and len(next_lows) > 0:
                if current_low < np.min(prev_lows) and current_low < np.min(next_lows):
                    swing_lows.append(float(current_low))
        
        # Удаляем дубликаты и сортируем
        swing_highs = sorted(list(set(swing_highs)), reverse=True)
        swing_lows = sorted(list(set(swing_lows)))
        
        return {
            'swing_highs': swing_highs,
            'swing_lows': swing_lows
        }
    
    @staticmethod
    def detect_volume_levels(df: pd.DataFrame, num_levels: int = 5) -> Dict[str, List[float]]:
        """
        Найти уровни максимального объема (Volume Profile).
        
        Args:
            df: DataFrame со свечами ['time', 'open', 'high', 'low', 'close', 'volume']
            num_levels: Количество уровней для поиска
            
        Returns:
            dict: {
                'high_volume_levels': [float, ...],  # уровни с высоким объемом
                'low_volume_levels': [float, ...]    # уровни с низким объемом (гэпы)
            }
        """
        if len(df) < 10:
            return {'high_volume_levels': [], 'low_volume_levels': []}
        
        # Простой подход: находим свечи с максимальным и минимальным объемом
        # и используем их high/low как уровни
        
        # Сортируем по объему
        sorted_by_volume = df.sort_values('volume', ascending=False)
        
        # Берем топ-N свечей с максимальным объемом
        high_volume_candles = sorted_by_volume.head(num_levels)
        high_volume_levels = []
        
        for _, candle in high_volume_candles.iterrows():
            # Используем среднюю цену свечи как уровень
            level = (candle['high'] + candle['low']) / 2
            high_volume_levels.append(float(level))
        
        # Берем свечи с минимальным объемом (гэпы/зоны низкой ликвидности)
        low_volume_candles = sorted_by_volume.tail(num_levels)
        low_volume_levels = []
        
        for _, candle in low_volume_candles.iterrows():
            level = (candle['high'] + candle['low']) / 2
            low_volume_levels.append(float(level))
        
        # Удаляем дубликаты и сортируем
        high_volume_levels = sorted(list(set(high_volume_levels)), reverse=True)
        low_volume_levels = sorted(list(set(low_volume_levels)))
        
        return {
            'high_volume_levels': high_volume_levels,
            'low_volume_levels': low_volume_levels
        }
    
    @staticmethod
    def get_recent_extremes(df: pd.DataFrame, lookback: int = 20) -> Dict[str, float]:
        """
        Получить high/low последних N свечей.
        
        Args:
            df: DataFrame со свечами ['time', 'open', 'high', 'low', 'close', 'volume']
            lookback: Количество свечей для анализа
            
        Returns:
            dict: {
                'recent_high': float,  # максимальный high за период
                'recent_low': float    # минимальный low за период
            }
        """
        if len(df) == 0:
            return {'recent_high': 0.0, 'recent_low': 0.0}
        
        recent_df = df.tail(lookback) if len(df) > lookback else df
        
        recent_high = float(recent_df['high'].max())
        recent_low = float(recent_df['low'].min())
        
        return {
            'recent_high': recent_high,
            'recent_low': recent_low
        }
    
    @staticmethod
    def get_all_levels(df: pd.DataFrame, lookback: int = 50, swing_period: int = 3, 
                       num_volume_levels: int = 5) -> Dict[str, any]:
        """
        Получить все структурные уровни за один вызов.
        
        Args:
            df: DataFrame со свечами
            lookback: Количество свечей для swing levels
            swing_period: Период для определения swing
            num_volume_levels: Количество уровней объема
            
        Returns:
            dict: {
                'swing_highs': [float],
                'swing_lows': [float],
                'high_volume_levels': [float],
                'low_volume_levels': [float],
                'recent_high': float,
                'recent_low': float
            }
        """
        swing_levels = StructuralLevelsDetector.detect_swing_levels(df, lookback, swing_period)
        volume_levels = StructuralLevelsDetector.detect_volume_levels(df, num_volume_levels)
        extremes = StructuralLevelsDetector.get_recent_extremes(df, lookback)
        
        return {
            'swing_highs': swing_levels['swing_highs'],
            'swing_lows': swing_levels['swing_lows'],
            'high_volume_levels': volume_levels['high_volume_levels'],
            'low_volume_levels': volume_levels['low_volume_levels'],
            'recent_high': extremes['recent_high'],
            'recent_low': extremes['recent_low']
        }



