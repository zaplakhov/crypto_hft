"""
Sliding Window для хранения сделок и расчета реального объема за период.
Использует collections.deque для O(1) операций добавления и удаления.
"""
import time
from collections import deque
from typing import Tuple, Optional
import config


class SlidingWindow:
    """
    Скользящее окно для хранения сделок (timestamp, volume, price).
    Оптимизировано для O(1) операций обновления.
    """
    
    def __init__(self, window_seconds: Optional[int] = None):
        """
        Инициализация sliding window.
        
        Args:
            window_seconds: Размер окна в секундах (по умолчанию из config)
        """
        self.window_seconds = window_seconds or getattr(config, 'SLIDING_WINDOW_SECONDS', 60)
        self.trades = deque()  # (timestamp, volume, price)
        self.total_volume = 0.0  # Суммарный объем в окне
        
    def add_trade(self, volume: float, price: float, timestamp: Optional[float] = None):
        """
        Добавить сделку в окно.
        
        Args:
            volume: Объем сделки (в базовой валюте, например USDT)
            price: Цена сделки
            timestamp: Временная метка (по умолчанию текущее время)
        """
        if timestamp is None:
            timestamp = time.time()
        
        self.trades.append((timestamp, volume, price))
        self.total_volume += volume
        
        # Удаляем устаревшие сделки
        self._cleanup_old(timestamp)
    
    def _cleanup_old(self, current_time: float):
        """Удалить устаревшие сделки из окна."""
        cutoff_time = current_time - self.window_seconds
        
        while self.trades and self.trades[0][0] < cutoff_time:
            _, volume, _ = self.trades.popleft()
            self.total_volume -= volume
    
    def get_volume(self, current_time: Optional[float] = None) -> float:
        """
        Получить суммарный объем за окно.
        
        Args:
            current_time: Текущее время (по умолчанию time.time())
            
        Returns:
            Суммарный объем в окне
        """
        if current_time is None:
            current_time = time.time()
        
        # Очистка устаревших перед возвратом
        self._cleanup_old(current_time)
        
        return self.total_volume
    
    def get_trade_count(self, current_time: Optional[float] = None) -> int:
        """
        Получить количество сделок в окне.
        
        Args:
            current_time: Текущее время (по умолчанию time.time())
            
        Returns:
            Количество сделок в окне
        """
        if current_time is None:
            current_time = time.time()
        
        self._cleanup_old(current_time)
        
        return len(self.trades)
    
    def get_vwap(self, current_time: Optional[float] = None) -> Optional[float]:
        """
        Получить Volume-Weighted Average Price (VWAP) за окно.
        
        Args:
            current_time: Текущее время (по умолчанию time.time())
            
        Returns:
            VWAP или None если нет сделок
        """
        if current_time is None:
            current_time = time.time()
        
        self._cleanup_old(current_time)
        
        if not self.trades:
            return None
        
        total_value = sum(volume * price for _, volume, price in self.trades)
        total_volume = self.total_volume
        
        if total_volume == 0:
            return None
        
        return total_value / total_volume
    
    def clear(self):
        """Очистить окно."""
        self.trades.clear()
        self.total_volume = 0.0


class MultiSymbolSlidingWindow:
    """
    Управление sliding windows для нескольких символов.
    """
    
    def __init__(self, window_seconds: Optional[int] = None):
        """
        Инициализация.
        
        Args:
            window_seconds: Размер окна в секундах
        """
        self.window_seconds = window_seconds or getattr(config, 'SLIDING_WINDOW_SECONDS', 60)
        self.windows = {}  # symbol -> SlidingWindow
    
    def add_trade(self, symbol: str, volume: float, price: float, timestamp: Optional[float] = None):
        """
        Добавить сделку для символа.
        
        Args:
            symbol: Символ (например, 'BTC/USDT:USDT')
            volume: Объем сделки
            price: Цена сделки
            timestamp: Временная метка
        """
        if symbol not in self.windows:
            self.windows[symbol] = SlidingWindow(self.window_seconds)
        
        self.windows[symbol].add_trade(volume, price, timestamp)
    
    def get_volume(self, symbol: str, current_time: Optional[float] = None) -> float:
        """Получить объем для символа."""
        if symbol not in self.windows:
            return 0.0
        return self.windows[symbol].get_volume(current_time)
    
    def get_vwap(self, symbol: str, current_time: Optional[float] = None) -> Optional[float]:
        """Получить VWAP для символа."""
        if symbol not in self.windows:
            return None
        return self.windows[symbol].get_vwap(current_time)
    
    def get_all_volumes(self, current_time: Optional[float] = None) -> dict:
        """
        Получить объемы для всех символов.
        
        Returns:
            dict: {symbol: volume}
        """
        if current_time is None:
            current_time = time.time()
        
        return {
            symbol: window.get_volume(current_time)
            for symbol, window in self.windows.items()
        }
    
    def remove_symbol(self, symbol: str):
        """
        Удалить символ из sliding window.
        
        Args:
            symbol: Символ для удаления
        """
        if symbol in self.windows:
            del self.windows[symbol]
    
    def remove_symbols_not_in_list(self, active_symbols: set):
        """
        Удалить все символы, которых нет в списке активных.
        
        Args:
            active_symbols: Множество активных символов
        """
        symbols_to_remove = [s for s in self.windows.keys() if s not in active_symbols]
        for symbol in symbols_to_remove:
            self.remove_symbol(symbol)
        return len(symbols_to_remove)

