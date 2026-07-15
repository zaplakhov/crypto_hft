"""
Тесты для кластеризации всплесков объема.
"""
import unittest
import time
from collections import deque
from strategies.volume_spike import VolumeSpikeDetector
from data.sliding_window import MultiSymbolSlidingWindow


class MockSlidingWindow:
    """Мок для MultiSymbolSlidingWindow."""
    
    def get_volume(self, symbol, current_time=None):
        """Возвращает фиксированный объем."""
        return 100000.0


class TestVolumeSpikeCluster(unittest.TestCase):
    """Тесты кластеризации всплесков объема."""
    
    def setUp(self):
        """Инициализация тестов."""
        self.sliding_window = MockSlidingWindow()
        self.detector = VolumeSpikeDetector(self.sliding_window)
        self.detector.spike_cluster_window_seconds = 300  # 5 минут
    
    def test_record_spike(self):
        """Тест записи всплеска."""
        symbol = "BTC/USDT:USDT"
        timestamp = time.time()
        
        self.detector.record_spike(symbol, timestamp)
        
        self.assertIn(symbol, self.detector.spike_history)
        self.assertEqual(len(self.detector.spike_history[symbol]), 1)
    
    def test_get_spike_count(self):
        """Тест подсчета всплесков."""
        symbol = "BTC/USDT:USDT"
        current_time = time.time()
        
        # Записываем несколько всплесков
        self.detector.record_spike(symbol, current_time - 100)  # 100 секунд назад
        self.detector.record_spike(symbol, current_time - 50)   # 50 секунд назад
        self.detector.record_spike(symbol, current_time)         # сейчас
        
        count = self.detector.get_spike_count(symbol, window_seconds=200)
        self.assertEqual(count, 3)
    
    def test_get_spike_count_expired(self):
        """Тест подсчета с истекшими всплесками."""
        symbol = "BTC/USDT:USDT"
        current_time = time.time()
        
        # Записываем старый всплеск (за пределами окна)
        self.detector.record_spike(symbol, current_time - 400)  # 400 секунд назад
        
        count = self.detector.get_spike_count(symbol, window_seconds=200)
        self.assertEqual(count, 0)  # Должен быть очищен
    
    def test_is_spike_cluster(self):
        """Тест проверки кластера."""
        symbol = "BTC/USDT:USDT"
        current_time = time.time()
        
        # Записываем 2 всплеска (минимум для кластера)
        self.detector.record_spike(symbol, current_time - 50)
        self.detector.record_spike(symbol, current_time)
        
        is_cluster = self.detector.is_spike_cluster(symbol, min_spikes=2)
        self.assertTrue(is_cluster)
    
    def test_is_spike_cluster_single(self):
        """Тест проверки одиночного всплеска (не кластер)."""
        symbol = "BTC/USDT:USDT"
        current_time = time.time()
        
        # Записываем 1 всплеск
        self.detector.record_spike(symbol, current_time)
        
        is_cluster = self.detector.is_spike_cluster(symbol, min_spikes=2)
        self.assertFalse(is_cluster)
    
    def test_get_spike_cluster_info(self):
        """Тест получения информации о кластере."""
        symbol = "BTC/USDT:USDT"
        current_time = time.time()
        
        # Записываем несколько всплесков
        self.detector.record_spike(symbol, current_time - 100)
        self.detector.record_spike(symbol, current_time - 50)
        self.detector.record_spike(symbol, current_time)
        
        info = self.detector.get_spike_cluster_info(symbol)
        
        self.assertEqual(info['count'], 3)
        self.assertGreater(info['time_range'], 0)
        self.assertGreater(info['first_spike'], 0)
        self.assertGreater(info['last_spike'], 0)
    
    def test_get_spike_cluster_info_empty(self):
        """Тест получения информации о пустом кластере."""
        symbol = "BTC/USDT:USDT"
        
        info = self.detector.get_spike_cluster_info(symbol)
        
        self.assertEqual(info['count'], 0)
        self.assertEqual(info['time_range'], 0.0)


if __name__ == '__main__':
    unittest.main()



