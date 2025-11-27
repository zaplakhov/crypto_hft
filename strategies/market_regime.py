"""
Market Regime Detection - определение режима рынка (тренд/флэт, волатильность).
"""
import pandas as pd
import numpy as np
from typing import Dict, Any, List, Optional
from strategies.analyzer import ManualTA


class MarketRegimeDetector:
    """
    Детектор режима рынка на основе ATR, EMA и структуры цены.
    Определяет: тренд/флэт, высокая/низкая волатильность.
    """
    
    def __init__(self, exchange=None):
        """
        Инициализация детектора.
        
        Args:
            exchange: Exchange объект для получения данных (опционально)
        """
        self.exchange = exchange
    
    async def detect_regime(self, symbol: str, exchange, timeframes: List[str] = ['1h', '4h']) -> Dict[str, Any]:
        """
        Определить режим рынка для символа.
        
        Args:
            symbol: Символ для анализа
            exchange: Exchange объект для получения данных
            timeframes: Список таймфреймов для анализа
            
        Returns:
            dict: {
                'regime': str,  # 'TRENDING_UP' / 'TRENDING_DOWN' / 'FLAT' / 'HIGH_VOLATILITY' / 'LOW_VOLATILITY'
                'trend_regime': str,  # 'TRENDING_UP' / 'TRENDING_DOWN' / 'FLAT'
                'volatility_regime': str,  # 'HIGH_VOLATILITY' / 'LOW_VOLATILITY'
                'timeframes': Dict[str, Dict],  # данные по каждому ТФ
                'overall_strength': float  # сила тренда 0-1
            }
        """
        if not exchange:
            return self._default_regime()
        
        timeframe_data = {}
        
        for tf in timeframes:
            try:
                candles = await exchange.fetch_ohlcv(symbol, timeframe=tf, limit=300)
                if not candles or len(candles) < 50:
                    continue
                
                df = pd.DataFrame(
                    candles,
                    columns=['time', 'open', 'high', 'low', 'close', 'volume']
                )
                
                # Расчет индикаторов
                ema_200 = ManualTA.calculate_ema(df['close'], span=200).iloc[-1]
                atr = ManualTA.calculate_atr(df).iloc[-1]
                current_price = df['close'].iloc[-1]
                
                # Определение режимов
                trend_regime = self._calculate_trend_regime(df, ema_200, current_price)
                volatility_regime = self._calculate_volatility_regime(df, atr, current_price)
                price_structure = self._analyze_price_structure(df)
                
                timeframe_data[tf] = {
                    'trend_regime': trend_regime,
                    'volatility_regime': volatility_regime,
                    'price_structure': price_structure,
                    'ema_200': ema_200,
                    'atr': atr,
                    'price': current_price,
                    'atr_pct': (atr / current_price * 100) if current_price > 0 else 0
                }
            except Exception:
                continue
        
        if not timeframe_data:
            return self._default_regime()
        
        # Агрегация результатов по всем ТФ
        overall_trend_regime = self._aggregate_trend_regime(timeframe_data)
        overall_volatility_regime = self._aggregate_volatility_regime(timeframe_data)
        overall_strength = self._calculate_overall_strength(timeframe_data)
        
        # Определение общего режима
        regime = self._determine_overall_regime(overall_trend_regime, overall_volatility_regime)
        
        return {
            'regime': regime,
            'trend_regime': overall_trend_regime,
            'volatility_regime': overall_volatility_regime,
            'timeframes': timeframe_data,
            'overall_strength': overall_strength
        }
    
    def _calculate_trend_regime(self, df: pd.DataFrame, ema_200: float, current_price: float) -> str:
        """
        Определить режим тренда.
        
        Args:
            df: DataFrame со свечами
            ema_200: Значение EMA200
            current_price: Текущая цена
            
        Returns:
            'TRENDING_UP' / 'TRENDING_DOWN' / 'FLAT'
        """
        if pd.isna(ema_200) or ema_200 == 0:
            return 'FLAT'
        
        # Простое сравнение цены с EMA200
        price_above_ema = current_price > ema_200
        
        # Анализ структуры цены для подтверждения
        price_structure = self._analyze_price_structure(df)
        
        # Если цена выше EMA и структура подтверждает рост
        if price_above_ema and price_structure.get('trend_direction') == 'UP':
            return 'TRENDING_UP'
        # Если цена ниже EMA и структура подтверждает падение
        elif not price_above_ema and price_structure.get('trend_direction') == 'DOWN':
            return 'TRENDING_DOWN'
        # Если структура неопределенная или противоречивая
        else:
            return 'FLAT'
    
    def _calculate_volatility_regime(self, df: pd.DataFrame, atr: float, current_price: float) -> str:
        """
        Определить режим волатильности.
        
        Args:
            df: DataFrame со свечами
            atr: Значение ATR
            current_price: Текущая цена
            
        Returns:
            'HIGH_VOLATILITY' / 'LOW_VOLATILITY'
        """
        if current_price == 0 or pd.isna(atr):
            return 'LOW_VOLATILITY'
        
        # ATR в процентах от цены
        atr_pct = (atr / current_price) * 100
        
        # Пороги (можно настроить через config)
        # Высокая волатильность: ATR > 2% от цены
        # Низкая волатильность: ATR < 1% от цены
        if atr_pct > 2.0:
            return 'HIGH_VOLATILITY'
        elif atr_pct < 1.0:
            return 'LOW_VOLATILITY'
        else:
            # Средняя волатильность - считаем высокой для консервативности
            return 'HIGH_VOLATILITY'
    
    def _analyze_price_structure(self, df: pd.DataFrame, lookback: int = 20) -> Dict[str, Any]:
        """
        Анализ структуры цены (higher highs / lower lows).
        
        Args:
            df: DataFrame со свечами
            lookback: Количество свечей для анализа
            
        Returns:
            dict: {
                'trend_direction': 'UP' / 'DOWN' / 'NEUTRAL',
                'higher_highs': int,
                'lower_lows': int
            }
        """
        if len(df) < lookback:
            lookback = len(df)
        
        recent_df = df.tail(lookback)
        
        # Найти локальные максимумы и минимумы
        highs = recent_df['high'].values
        lows = recent_df['low'].values
        
        # Простой анализ: сравниваем последние максимумы/минимумы
        # Берем последние 5 максимумов и минимумов
        recent_highs = highs[-5:]
        recent_lows = lows[-5:]
        
        # Проверка на higher highs
        higher_highs = 0
        for i in range(1, len(recent_highs)):
            if recent_highs[i] > recent_highs[i-1]:
                higher_highs += 1
        
        # Проверка на lower lows
        lower_lows = 0
        for i in range(1, len(recent_lows)):
            if recent_lows[i] < recent_lows[i-1]:
                lower_lows += 1
        
        # Определение направления тренда
        if higher_highs > lower_lows and higher_highs >= 2:
            trend_direction = 'UP'
        elif lower_lows > higher_highs and lower_lows >= 2:
            trend_direction = 'DOWN'
        else:
            trend_direction = 'NEUTRAL'
        
        return {
            'trend_direction': trend_direction,
            'higher_highs': higher_highs,
            'lower_lows': lower_lows
        }
    
    def _aggregate_trend_regime(self, timeframe_data: Dict[str, Dict]) -> str:
        """
        Агрегировать режим тренда по всем ТФ.
        
        Args:
            timeframe_data: Данные по каждому ТФ
            
        Returns:
            'TRENDING_UP' / 'TRENDING_DOWN' / 'FLAT'
        """
        trends = [data.get('trend_regime') for data in timeframe_data.values()]
        
        up_count = trends.count('TRENDING_UP')
        down_count = trends.count('TRENDING_DOWN')
        
        if up_count > down_count:
            return 'TRENDING_UP'
        elif down_count > up_count:
            return 'TRENDING_DOWN'
        else:
            return 'FLAT'
    
    def _aggregate_volatility_regime(self, timeframe_data: Dict[str, Dict]) -> str:
        """
        Агрегировать режим волатильности по всем ТФ.
        
        Args:
            timeframe_data: Данные по каждому ТФ
            
        Returns:
            'HIGH_VOLATILITY' / 'LOW_VOLATILITY'
        """
        volatilities = [data.get('volatility_regime') for data in timeframe_data.values()]
        
        high_count = volatilities.count('HIGH_VOLATILITY')
        low_count = volatilities.count('LOW_VOLATILITY')
        
        # Если большинство ТФ показывают высокую волатильность
        if high_count >= low_count:
            return 'HIGH_VOLATILITY'
        else:
            return 'LOW_VOLATILITY'
    
    def _calculate_overall_strength(self, timeframe_data: Dict[str, Dict]) -> float:
        """
        Рассчитать общую силу тренда (0-1).
        
        Args:
            timeframe_data: Данные по каждому ТФ
            
        Returns:
            float: Сила тренда от 0 до 1
        """
        if not timeframe_data:
            return 0.0
        
        strengths = []
        
        for data in timeframe_data.values():
            price_structure = data.get('price_structure', {})
            trend_direction = price_structure.get('trend_direction', 'NEUTRAL')
            
            # Простая оценка силы на основе структуры
            if trend_direction == 'UP':
                strength = 0.7 + min(0.3, data.get('atr_pct', 0) / 10.0)
            elif trend_direction == 'DOWN':
                strength = 0.7 + min(0.3, data.get('atr_pct', 0) / 10.0)
            else:
                strength = 0.3
            
            strengths.append(strength)
        
        return sum(strengths) / len(strengths) if strengths else 0.0
    
    def _determine_overall_regime(self, trend_regime: str, volatility_regime: str) -> str:
        """
        Определить общий режим рынка.
        
        Args:
            trend_regime: Режим тренда
            volatility_regime: Режим волатильности
            
        Returns:
            Общий режим рынка
        """
        # Приоритет тренду, если он есть
        if trend_regime in ['TRENDING_UP', 'TRENDING_DOWN']:
            return trend_regime
        # Если флэт, возвращаем режим волатильности
        elif volatility_regime == 'HIGH_VOLATILITY':
            return 'HIGH_VOLATILITY'
        else:
            return 'LOW_VOLATILITY'
    
    def _default_regime(self) -> Dict[str, Any]:
        """Возвратить режим по умолчанию при ошибке."""
        return {
            'regime': 'FLAT',
            'trend_regime': 'FLAT',
            'volatility_regime': 'LOW_VOLATILITY',
            'timeframes': {},
            'overall_strength': 0.0
        }

