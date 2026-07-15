"""
Base Strategy - базовый класс для всех торговых стратегий.
"""
from abc import ABC, abstractmethod
from typing import Dict, Optional, Any, Tuple


class BaseStrategy(ABC):
    """Базовый класс для всех торговых стратегий."""
    
    @abstractmethod
    async def analyze(self, symbol: str, exchange, orderbook_manager=None, 
                     sliding_window=None, market_regime: Optional[Dict] = None,
                     current_price: Optional[float] = None) -> Optional[Dict[str, Any]]:
        """
        Анализ символа и поиск возможности входа.
        
        Args:
            symbol: Символ для анализа
            exchange: Exchange объект
            orderbook_manager: OrderBookManager (опционально, для WebSocket режима)
            sliding_window: MultiSymbolSlidingWindow (опционально, для WebSocket режима)
            market_regime: Данные о режиме рынка (опционально)
            current_price: Текущая цена (опционально, для оптимизации)
            
        Returns:
            dict или None: {
                'price': float,
                'plan': dict,  # торговый план (stop_loss, take_profit, и т.д.)
                'strategy': str,  # имя стратегии
                'trigger': str,  # описание триггера
                ... (дополнительные поля)
            }
        """
        pass
    
    @abstractmethod
    def get_name(self) -> str:
        """
        Получить имя стратегии.
        
        Returns:
            str: Имя стратегии ('spike', 'range', 'mean_reversion', 'micro_trend')
        """
        pass
    
    def is_enabled(self) -> bool:
        """
        Проверить, включена ли стратегия.
        
        Returns:
            bool: True если стратегия включена
        """
        import config
        strategy_name = self.get_name()
        if strategy_name == 'spike':
            return True  # Spike стратегия всегда доступна
        elif strategy_name == 'range':
            return getattr(config, 'RANGE_TRADING_ENABLED', True)
        elif strategy_name == 'mean_reversion':
            return getattr(config, 'MEAN_REVERSION_ENABLED', True)
        elif strategy_name == 'micro_trend':
            return getattr(config, 'MICRO_TREND_ENABLED', True)
        return False


