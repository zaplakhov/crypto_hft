"""
Spike Strategy - обертка над существующей логикой всплесков объема.
"""
from typing import Dict, Optional, Any
from strategies.base_strategy import BaseStrategy


class SpikeStrategy(BaseStrategy):
    """Стратегия на основе всплесков объема (текущая основная стратегия)."""
    
    def __init__(self, volume_spike_detector, signal_processor, orderbook_manager):
        """
        Инициализация spike стратегии.
        
        Args:
            volume_spike_detector: VolumeSpikeDetector
            signal_processor: SignalProcessor
            orderbook_manager: OrderBookManager
        """
        self.volume_spike_detector = volume_spike_detector
        self.signal_processor = signal_processor
        self.orderbook_manager = orderbook_manager
    
    def get_name(self) -> str:
        """Получить имя стратегии."""
        return 'spike'
    
    async def analyze(self, symbol: str, exchange, orderbook_manager=None,
                     sliding_window=None, market_regime: Optional[Dict] = None,
                     current_price: Optional[float] = None,
                     current_time: Optional[float] = None,
                     volume: Optional[float] = None,
                     dynamic_blacklist: Optional[Dict] = None) -> Optional[Dict[str, Any]]:
        """
        Анализ символа на всплеск объема (существующая логика).
        
        Args:
            symbol: Символ для анализа
            exchange: Exchange объект
            orderbook_manager: OrderBookManager (используется из self)
            sliding_window: MultiSymbolSlidingWindow (для обновления детектора)
            market_regime: Данные о режиме рынка
            current_price: Текущая цена
            current_time: Текущее время
            volume: Текущий объем
            dynamic_blacklist: Динамический черный список
            
        Returns:
            dict или None: контекст для сделки
        """
        import config
        import time
        
        if current_time is None:
            current_time = time.time()
        
        # Обновить детектор если есть sliding_window
        if sliding_window and self.volume_spike_detector:
            self.volume_spike_detector.update(symbol, current_time)
        
        # Проверить на всплеск
        if not self.volume_spike_detector:
            return None
        
        is_spike = self.volume_spike_detector.is_spike(symbol)
        if not is_spike:
            return None
        
        zscore = self.volume_spike_detector.get_zscore(symbol)
        if zscore is None:
            return None
        
        # Получить orderbook
        ob = self.orderbook_manager.get_or_create(symbol) if self.orderbook_manager else None
        
        # Проверка кластеризации всплесков
        spike_cluster_enabled = getattr(config, 'SPIKE_CLUSTER_ENABLED', True)
        is_cluster = False
        spike_cluster_count = 0
        obi_improvement = False
        adaptive_clustering = getattr(config, 'SPIKE_CLUSTER_ADAPTIVE', True)
        cluster_bypass_threshold = getattr(config, 'SPIKE_CLUSTER_ZSCORE_BYPASS', 4.5)
        
        bypass_cluster = False
        if adaptive_clustering and zscore and zscore >= cluster_bypass_threshold:
            bypass_cluster = True
        
        if spike_cluster_enabled and not bypass_cluster:
            is_cluster = self.volume_spike_detector.is_spike_cluster(symbol)
            spike_cluster_count = self.volume_spike_detector.get_spike_count(symbol)
            
            if ob:
                current_obi = ob.calculate_obi()
                # OBI improvement проверяется в вызывающем коде
                if current_obi is not None:
                    obi_improvement = True  # Упрощенная версия, полная логика в engine
            
            if adaptive_clustering and zscore:
                if zscore > 3.5:
                    spike_with_obi_enabled = getattr(config, 'SPIKE_WITH_OBI_IMPROVEMENT_ENABLED', True)
                    if not is_cluster and not (spike_with_obi_enabled and obi_improvement):
                        return None
                else:
                    if not is_cluster:
                        return None
            else:
                spike_with_obi_enabled = getattr(config, 'SPIKE_WITH_OBI_IMPROVEMENT_ENABLED', True)
                if not is_cluster and not (spike_with_obi_enabled and obi_improvement):
                    return None
        
        # Получить текущую цену
        if not current_price:
            if ob:
                current_price = ob.get_best_bid() or ob.get_best_ask()
            if not current_price:
                try:
                    ticker = await exchange.fetch_ticker(symbol)
                    current_price = ticker['last']
                except Exception:
                    return None
        
        # Полный анализ контекста
        percentage = 0.0
        context, reason = await self.signal_processor.analyze_full_context(
            symbol, percentage, dynamic_blacklist, zscore=zscore
        )
        
        if not context:
            return None
        
        # Формируем trigger message
        trigger_msg = "VOLUME_SPIKE"
        if is_cluster:
            trigger_msg = f"VOLUME_CLUSTER({spike_cluster_count})"
        elif obi_improvement:
            trigger_msg = "VOLUME_SPIKE+OBI"
        
        # Добавляем информацию о стратегии
        context['strategy'] = 'spike'
        context['trigger'] = trigger_msg
        context['zscore'] = zscore
        context['spike_cluster_count'] = spike_cluster_count
        context['obi_improvement'] = obi_improvement
        
        return context


