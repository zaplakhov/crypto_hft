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
        
        # История всплесков для кластеризации: deque из timestamp для каждого символа
        self.spike_history: Dict[str, deque] = {}
        
        # Окно для кластеризации всплесков (по умолчанию 5 минут)
        self.spike_cluster_window_seconds = getattr(config, 'SPIKE_CLUSTER_WINDOW_SECONDS', 300)
        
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
        
        # Записать всплеск в историю если это всплеск
        if zscore is not None and zscore > self.zscore_threshold:
            self.record_spike(symbol, current_time)
    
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
        
        # Адаптивное окно для низкой активности
        adaptive_window = getattr(config, 'ZSCORE_ADAPTIVE_WINDOW', True)
        low_volume_threshold = getattr(config, 'ZSCORE_LOW_VOLUME_THRESHOLD', 1000)
        use_median = getattr(config, 'ZSCORE_USE_MEDIAN', False)
        
        # Если средний объем очень низкий, используем более длинное окно
        mean_volume = np.mean(volumes)
        if adaptive_window and mean_volume < low_volume_threshold and len(volumes) < len(history):
            # Используем все доступные данные из истории (более длинное окно)
            # Это уже сделано через volume_history, который хранит данные за zscore_window_seconds
            pass
        
        # Рассчитать среднее/медиану и стандартное отклонение
        if use_median:
            # Использовать медиану вместо среднего (более устойчиво к выбросам)
            center_value = np.median(volumes)
            # Для медианы используем MAD (Median Absolute Deviation) вместо std
            mad = np.median(np.abs(volumes - center_value))
            if mad == 0:
                # Если MAD = 0, используем стандартное отклонение как fallback
                std = np.std(volumes)
            else:
                # Приблизительно: MAD ≈ 0.6745 * std для нормального распределения
                std = mad / 0.6745
        else:
            center_value = np.mean(volumes)
            std = np.std(volumes)
        
        if std == 0:
            return None
        
        # Z-Score
        zscore = (current_volume - center_value) / std
        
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
    
    def record_spike(self, symbol: str, timestamp: float):
        """
        Записать всплеск в историю для кластеризации.
        
        Args:
            symbol: Символ
            timestamp: Временная метка всплеска
        """
        if symbol not in self.spike_history:
            self.spike_history[symbol] = deque()
        
        self.spike_history[symbol].append(timestamp)
        
        # Очистка устаревших записей
        cutoff_time = timestamp - self.spike_cluster_window_seconds
        while (self.spike_history[symbol] and 
               self.spike_history[symbol][0] < cutoff_time):
            self.spike_history[symbol].popleft()
    
    def get_spike_count(self, symbol: str, window_seconds: Optional[int] = None) -> int:
        """
        Получить количество всплесков за окно времени.
        
        Args:
            symbol: Символ
            window_seconds: Размер окна в секундах (по умолчанию из spike_cluster_window_seconds)
            
        Returns:
            Количество всплесков за окно
        """
        if symbol not in self.spike_history:
            return 0
        
        window = window_seconds or self.spike_cluster_window_seconds
        current_time = time.time()
        cutoff_time = current_time - window
        
        # Подсчет всплесков в окне
        count = 0
        for spike_time in self.spike_history[symbol]:
            if spike_time >= cutoff_time:
                count += 1
        
        return count
    
    def is_spike_cluster(self, symbol: str, min_spikes: Optional[int] = None) -> bool:
        """
        Проверить наличие кластера всплесков.
        
        Args:
            symbol: Символ для проверки
            min_spikes: Минимальное количество всплесков для кластера (по умолчанию из config)
            
        Returns:
            True если найдено ≥min_spikes всплесков за окно
        """
        if min_spikes is None:
            min_spikes = getattr(config, 'SPIKE_CLUSTER_MIN_SPIKES', 2)
        
        spike_count = self.get_spike_count(symbol)
        return spike_count >= min_spikes
    
    def get_spike_cluster_info(self, symbol: str) -> Dict[str, any]:
        """
        Получить метаданные кластера всплесков.
        
        Args:
            symbol: Символ
            
        Returns:
            dict: {
                'count': int,  # количество всплесков
                'time_range': float,  # временной диапазон в секундах
                'first_spike': float,  # время первого всплеска
                'last_spike': float  # время последнего всплеска
            }
        """
        if symbol not in self.spike_history or not self.spike_history[symbol]:
            return {
                'count': 0,
                'time_range': 0.0,
                'first_spike': 0.0,
                'last_spike': 0.0
            }
        
        spikes = list(self.spike_history[symbol])
        if not spikes:
            return {
                'count': 0,
                'time_range': 0.0,
                'first_spike': 0.0,
                'last_spike': 0.0
            }
        
        first_spike = min(spikes)
        last_spike = max(spikes)
        time_range = last_spike - first_spike if len(spikes) > 1 else 0.0
        
        return {
            'count': len(spikes),
            'time_range': time_range,
            'first_spike': first_spike,
            'last_spike': last_spike
        }
    
    def remove_symbol(self, symbol: str):
        """
        Удалить символ из детектора (очистить всю историю).
        
        Args:
            symbol: Символ для удаления
        """
        if symbol in self.volume_history:
            del self.volume_history[symbol]
        if symbol in self.current_zscores:
            del self.current_zscores[symbol]
        if symbol in self.spike_history:
            del self.spike_history[symbol]
    
    def remove_symbols_not_in_list(self, active_symbols: set):
        """
        Удалить все символы, которых нет в списке активных.
        
        Args:
            active_symbols: Множество активных символов
            
        Returns:
            Количество удаленных символов
        """
        all_symbols = set(self.volume_history.keys()) | set(self.current_zscores.keys()) | set(self.spike_history.keys())
        symbols_to_remove = all_symbols - active_symbols
        for symbol in symbols_to_remove:
            self.remove_symbol(symbol)
        return len(symbols_to_remove)

