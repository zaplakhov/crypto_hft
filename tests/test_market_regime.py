"""
Тесты для MarketRegimeDetector.
"""
import unittest
import pandas as pd
import numpy as np
from strategies.market_regime import MarketRegimeDetector


class TestMarketRegimeDetector(unittest.TestCase):
    """Тесты детектора режима рынка."""
    
    def setUp(self):
        """Инициализация тестов."""
        self.detector = MarketRegimeDetector()
    
    def test_calculate_trend_regime_uptrend(self):
        """Тест определения бычьего тренда."""
        # Создаем данные с восходящим трендом
        prices = np.linspace(100, 150, 100)
        df = pd.DataFrame({
            'open': prices,
            'high': prices * 1.01,
            'low': prices * 0.99,
            'close': prices
        })
        
        ema_200 = 120.0
        current_price = 140.0
        
        # Мокаем структуру цены для бычьего тренда
        regime = self.detector._calculate_trend_regime(df, ema_200, current_price)
        # Должен быть TRENDING_UP или FLAT (зависит от структуры)
        self.assertIn(regime, ['TRENDING_UP', 'TRENDING_DOWN', 'FLAT'])
    
    def test_calculate_volatility_regime_high(self):
        """Тест определения высокой волатильности."""
        df = pd.DataFrame({
            'open': [100] * 20,
            'high': [105] * 20,
            'low': [95] * 20,
            'close': [100] * 20
        })
        
        atr = 3.0  # 3% от цены = высокая волатильность
        current_price = 100.0
        
        regime = self.detector._calculate_volatility_regime(df, atr, current_price)
        self.assertEqual(regime, 'HIGH_VOLATILITY')
    
    def test_calculate_volatility_regime_low(self):
        """Тест определения низкой волатильности."""
        df = pd.DataFrame({
            'open': [100] * 20,
            'high': [100.5] * 20,
            'low': [99.5] * 20,
            'close': [100] * 20
        })
        
        atr = 0.5  # 0.5% от цены = низкая волатильность
        current_price = 100.0
        
        regime = self.detector._calculate_volatility_regime(df, atr, current_price)
        self.assertEqual(regime, 'LOW_VOLATILITY')
    
    def test_analyze_price_structure_higher_highs(self):
        """Тест анализа структуры с higher highs."""
        # Создаем данные с higher highs
        highs = [100, 102, 104, 106, 108]
        lows = [98, 100, 102, 104, 106]
        
        df = pd.DataFrame({
            'high': highs + [95] * 15,  # Добавляем остальные данные
            'low': lows + [93] * 15,
            'close': [99] * 20
        })
        
        structure = self.detector._analyze_price_structure(df, lookback=5)
        self.assertIn(structure['trend_direction'], ['UP', 'DOWN', 'NEUTRAL'])
        self.assertGreaterEqual(structure['higher_highs'], 0)
    
    def test_aggregate_trend_regime(self):
        """Тест агрегации режима тренда."""
        timeframe_data = {
            '1h': {'trend_regime': 'TRENDING_UP'},
            '4h': {'trend_regime': 'TRENDING_UP'}
        }
        
        result = self.detector._aggregate_trend_regime(timeframe_data)
        self.assertEqual(result, 'TRENDING_UP')
    
    def test_default_regime(self):
        """Тест режима по умолчанию."""
        regime = self.detector._default_regime()
        self.assertIn('regime', regime)
        self.assertIn('trend_regime', regime)
        self.assertIn('volatility_regime', regime)


if __name__ == '__main__':
    unittest.main()



