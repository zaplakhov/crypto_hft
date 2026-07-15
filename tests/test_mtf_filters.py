"""
Тесты для мульти-таймфреймных фильтров.
"""
import unittest
import pandas as pd
import numpy as np
from strategies.analyzer import ManualTA


class TestMTFFilters(unittest.TestCase):
    """Тесты мульти-таймфреймных фильтров."""
    
    def setUp(self):
        """Инициализация тестов."""
        pass
    
    def test_calculate_ema(self):
        """Тест расчета EMA."""
        series = pd.Series([100, 101, 102, 103, 104, 105])
        ema = ManualTA.calculate_ema(series, span=3)
        
        self.assertEqual(len(ema), len(series))
        self.assertFalse(pd.isna(ema.iloc[-1]))
    
    def test_calculate_rsi(self):
        """Тест расчета RSI."""
        series = pd.Series([100, 101, 102, 103, 104, 105])
        rsi = ManualTA.calculate_rsi(series, period=14)
        
        self.assertEqual(len(rsi), len(series))
        self.assertFalse(pd.isna(rsi.iloc[-1]))
    
    def test_calculate_atr(self):
        """Тест расчета ATR."""
        df = pd.DataFrame({
            'high': [105, 106, 107, 108, 109],
            'low': [95, 96, 97, 98, 99],
            'close': [100, 101, 102, 103, 104]
        })
        
        atr = ManualTA.calculate_atr(df, period=14)
        
        self.assertEqual(len(atr), len(df))
        self.assertGreaterEqual(atr.iloc[-1], 0)
    
    def test_mtf_cache_cleanup(self):
        """Тест очистки кеша мульти-ТФ данных."""
        # Добавляем старую запись в кеш
        old_time = 1000.0
        ManualTA._mtf_cache['test_key'] = {
            'data': {'1h': {'ema200': 100.0}},
            'timestamp': old_time
        }
        
        # Очистка кеша (TTL * 2 = 60 секунд)
        current_time = old_time + 100  # 100 секунд спустя
        ManualTA._clean_cache(current_time, cache_ttl=30)
        
        # Старая запись должна быть удалена
        self.assertNotIn('test_key', ManualTA._mtf_cache)


if __name__ == '__main__':
    unittest.main()



