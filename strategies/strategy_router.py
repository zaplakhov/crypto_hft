"""
Strategy Router - маршрутизатор для выбора активной стратегии.
"""
import config
from typing import Optional, Dict, Any
from strategies.base_strategy import BaseStrategy


class StrategyRouter:
    """Маршрутизатор стратегий для выбора активной стратегии."""
    
    def __init__(self):
        self.strategies: Dict[str, BaseStrategy] = {}
        self._active_strategy_name = None
    
    def register_strategy(self, strategy: BaseStrategy):
        """
        Зарегистрировать стратегию.
        
        Args:
            strategy: Экземпляр стратегии
        """
        name = strategy.get_name()
        self.strategies[name] = strategy
    
    def get_active_strategy(self) -> Optional[BaseStrategy]:
        """
        Получить активную стратегию на основе конфига.
        
        Returns:
            BaseStrategy или None
        """
        active_name = getattr(config, 'ACTIVE_STRATEGY', 'spike')
        
        # Если стратегия не изменилась, возвращаем кешированную
        if self._active_strategy_name == active_name and active_name in self.strategies:
            strategy = self.strategies[active_name]
            if strategy.is_enabled():
                return strategy
        
        # Ищем стратегию
        if active_name in self.strategies:
            strategy = self.strategies[active_name]
            if strategy.is_enabled():
                self._active_strategy_name = active_name
                return strategy
        
        # Fallback на spike стратегию
        if 'spike' in self.strategies:
            self._active_strategy_name = 'spike'
            return self.strategies['spike']
        
        return None
    
    def get_active_strategy_name(self) -> str:
        """
        Получить имя активной стратегии.
        
        Returns:
            str: Имя стратегии
        """
        strategy = self.get_active_strategy()
        if strategy:
            return strategy.get_name()
        return getattr(config, 'ACTIVE_STRATEGY', 'spike')
    
    def set_active_strategy(self, name: str) -> bool:
        """
        Установить активную стратегию (для Telegram команд).
        
        Args:
            name: Имя стратегии
            
        Returns:
            bool: True если стратегия установлена успешно
        """
        if name not in self.strategies:
            return False
        
        strategy = self.strategies[name]
        if not strategy.is_enabled():
            return False
        
        # Устанавливаем через конфиг (динамически)
        config.ACTIVE_STRATEGY = name
        self._active_strategy_name = name
        return True
    
    def get_available_strategies(self) -> Dict[str, bool]:
        """
        Получить список доступных стратегий и их статус.
        
        Returns:
            dict: {strategy_name: is_enabled}
        """
        result = {}
        for name, strategy in self.strategies.items():
            result[name] = strategy.is_enabled()
        return result

