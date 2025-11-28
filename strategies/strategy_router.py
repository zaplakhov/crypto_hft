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
        active_name = getattr(config, 'ACTIVE_STRATEGY', 'range')
        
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
        
        # Fallback: сначала range, потом spike
        if 'range' in self.strategies and self.strategies['range'].is_enabled():
            self._active_strategy_name = 'range'
            return self.strategies['range']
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
        return getattr(config, 'ACTIVE_STRATEGY', 'range')
    
    def set_active_strategy(self, name: str, executor=None, storage=None) -> tuple[bool, Optional[str]]:
        """
        Установить активную стратегию (для Telegram команд).
        
        Args:
            name: Имя стратегии
            executor: ExecutionEngine для проверки открытых сделок
            storage: Storage для обнуления статистики
            
        Returns:
            tuple: (success: bool, error_message: Optional[str])
        """
        if name not in self.strategies:
            return False, f"Стратегия '{name}' не найдена"
        
        strategy = self.strategies[name]
        if not strategy.is_enabled():
            return False, f"Стратегия '{name}' отключена"
        
        # Проверяем открытые сделки
        if executor and hasattr(executor, 'paper_positions'):
            open_positions = executor.paper_positions
            if open_positions:
                return False, "Закройте все сделки, остановите бота и переключите стратегию"
        
        # Обнуляем статистику и баланс для новой стратегии
        if storage and config.PAPER_TRADING:
            # Обнуляем статистику текущей стратегии (если есть)
            current_strategy = self.get_active_strategy_name()
            if current_strategy and current_strategy != name:
                storage.reset_stats_by_strategy(current_strategy)
            
            # Обнуляем баланс
            if executor:
                executor.paper_balance = config.PAPER_START_BALANCE
                executor.locked_margin = 0.0
        
        # Устанавливаем через конфиг (динамически)
        config.ACTIVE_STRATEGY = name
        self._active_strategy_name = name
        return True, None
    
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

