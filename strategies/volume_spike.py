"""
Volume Spike Detector с Z-Score расчетом.
Обнаруживает аномальные всплески объема на основе статистического анализа.
"""
import time
from collections import deque
from typing import Dict, Optional
import numpy as np
import config
from data.sliding_window import MultiSymbolSlidingWindow


class VolumeSpikeDetector:
    """
    Детектор всплесков объема на основе Z-Score.
    Поддерживает rolling history агрегированных объемов.
    """
    
    def __init__(self, sliding_window: MultiSymbolSlidingWindow, 
                 window_seconds: Optional[int] = None,
                 zscore_threshold: Optional[float] = None):
        """
        Инициализация детектора.
        
        Args:
            sliding_window: MultiSymbolSlidingWindow для получения объемов
            window_seconds: Размер окна для истории Z-Score (по умолчанию из config)
            zscore_threshold: Порог Z-Score для сигнала (по умолчанию 3.0)
        """
        self.sliding_window = sliding_window
        self.zscore_window_seconds = window_seconds or getattr(config, 'ZSCORE_WINDOW_SECONDS', 300)
        self.zscore_threshold = zscore_threshold or getattr(config, 'ZSCORE_THRESHOLD', 3.0)
        
        # История объемов для каждого символа: deque из (timestamp, volume)
        self.volume_history: Dict[str, deque] = {}
        
        # Текущие Z-Score для каждого символа
        self.current_zscores: Dict[str, float] = {}
        
    def _get_aggregated_volume(self, symbol: str, current_time: Optional[float] = None) -> float:
        """
        Получить агрегированный объем за окно для символа.
        
        Args:
            symbol: Символ
            current_time: Текущее время
            
        Returns:
            Агрегированный объем
        """
        return self.sliding_window.get_volume(symbol, current_time)
    
    def update(self, symbol: str, current_time: Optional[float] = None):
        """
        Обновить историю объемов и рассчитать Z-Score для символа.
        
        Args:
            symbol: Символ для обновления
            current_time: Текущее время (по умолчанию time.time())
        """
        if current_time is None:
            current_time = time.time()
        
        # Получить текущий объем
        current_volume = self._get_aggregated_volume(symbol, current_time)
        
        # Инициализировать историю если нужно
        if symbol not in self.volume_history:
            self.volume_history[symbol] = deque()
        
        # Добавить текущий объем в историю
        self.volume_history[symbol].append((current_time, current_volume))
        
        # Удалить устаревшие записи
        cutoff_time = current_time - self.zscore_window_seconds
        while (self.volume_history[symbol] and 
               self.volume_history[symbol][0][0] < cutoff_time):
            self.volume_history[symbol].popleft()
        
        # Рассчитать Z-Score если достаточно данных
        zscore = self._calculate_zscore(symbol, current_volume)
        self.current_zscores[symbol] = zscore
    
    def _calculate_zscore(self, symbol: str, current_volume: float) -> Optional[float]:
        """
        Рассчитать Z-Score для текущего объема.
        
        Z-Score = (current_volume - mean) / std
        
        Args:
            symbol: Символ
            current_volume: Текущий объем
            
        Returns:
            Z-Score или None если недостаточно данных
        """
        history = self.volume_history.get(symbol)
        
        if not history or len(history) < 10:  # Минимум 10 точек для статистики
            return None
        
        # Извлечь объемы из истории
        volumes = [vol for _, vol in history]
        
        if len(volumes) < 2:
            return None
        
        # Рассчитать среднее и стандартное отклонение
        mean = np.mean(volumes)
        std = np.std(volumes)
        
        if std == 0:
            return None
        
        # Z-Score
        zscore = (current_volume - mean) / std
        
        return zscore
    
    def is_spike(self, symbol: str) -> bool:
        """
        Проверить, является ли текущий объем всплеском.
        
        Args:
            symbol: Символ для проверки
            
        Returns:
            True если Z-Score превышает порог
        """
        zscore = self.current_zscores.get(symbol)
        if zscore is None:
            return False
        
        return zscore > self.zscore_threshold
    
    def get_zscore(self, symbol: str) -> Optional[float]:
        """
        Получить текущий Z-Score для символа.
        
        Args:
            symbol: Символ
            
        Returns:
            Z-Score или None
        """
        return self.current_zscores.get(symbol)
    
    def get_all_zscores(self) -> Dict[str, float]:
        """
        Получить все текущие Z-Score.
        
        Returns:
            dict: {symbol: zscore}
        """
        return self.current_zscores.copy()

