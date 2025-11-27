"""
Order Book Cache и Order Book Imbalance (OBI) расчет.
Поддерживает локальный кеш стакана, обновляемый через WebSocket deltas.
"""
from typing import Dict, List, Tuple, Optional
import config


class OrderBookCache:
    """
    Локальный кеш стакана заявок, обновляемый через WebSocket deltas.
    """
    
    def __init__(self, symbol: str, depth: int = 50):
        """
        Инициализация кеша стакана.
        
        Args:
            symbol: Символ (например, 'BTC/USDT:USDT')
            depth: Глубина стакана
        """
        self.symbol = symbol
        self.depth = depth
        self.bids: List[Tuple[float, float]] = []  # [(price, volume), ...]
        self.asks: List[Tuple[float, float]] = []  # [(price, volume), ...]
        self.last_update_time = 0.0
        
    def update_snapshot(self, bids: List[List[float]], asks: List[List[float]]):
        """
        Обновить стакан из snapshot (полный снимок).
        
        Args:
            bids: [[price, volume], ...] отсортированные по убыванию цены
            asks: [[price, volume], ...] отсортированные по возрастанию цены
        """
        import time
        self.bids = [(float(bid[0]), float(bid[1])) for bid in bids[:self.depth]]
        self.asks = [(float(ask[0]), float(ask[1])) for ask in asks[:self.depth]]
        self.last_update_time = time.time()
    
    def update_delta(self, bids: List[List[float]], asks: List[List[float]]):
        """
        Обновить стакан из delta (изменения).
        
        Args:
            bids: [[price, volume], ...] - если volume=0, удалить уровень
            asks: [[price, volume], ...] - если volume=0, удалить уровень
        """
        import time
        
        # Обновление bids
        bid_dict = {price: volume for price, volume in self.bids}
        for bid in bids:
            price, volume = float(bid[0]), float(bid[1])
            if volume == 0:
                bid_dict.pop(price, None)
            else:
                bid_dict[price] = volume
        
        # Сортировка bids по убыванию цены
        self.bids = sorted(bid_dict.items(), key=lambda x: x[0], reverse=True)[:self.depth]
        
        # Обновление asks
        ask_dict = {price: volume for price, volume in self.asks}
        for ask in asks:
            price, volume = float(ask[0]), float(ask[1])
            if volume == 0:
                ask_dict.pop(price, None)
            else:
                ask_dict[price] = volume
        
        # Сортировка asks по возрастанию цены
        self.asks = sorted(ask_dict.items(), key=lambda x: x[0])[:self.depth]
        
        self.last_update_time = time.time()
    
    def get_best_bid(self) -> Optional[float]:
        """Получить лучшую цену покупки."""
        return self.bids[0][0] if self.bids else None
    
    def get_best_ask(self) -> Optional[float]:
        """Получить лучшую цену продажи."""
        return self.asks[0][0] if self.asks else None
    
    def get_spread(self) -> Optional[float]:
        """
        Получить спред в процентах.
        
        Returns:
            Спред в процентах или None если нет данных
        """
        best_bid = self.get_best_bid()
        best_ask = self.get_best_ask()
        
        if best_bid is None or best_ask is None:
            return None
        
        if best_ask == 0:
            return None
        
        return ((best_ask - best_bid) / best_ask) * 100
    
    def get_total_bid_volume(self) -> float:
        """Получить суммарный объем бидов."""
        return sum(volume for _, volume in self.bids)
    
    def get_total_ask_volume(self) -> float:
        """Получить суммарный объем асков."""
        return sum(volume for _, volume in self.asks)
    
    def calculate_obi(self) -> Optional[float]:
        """
        Рассчитать Order Book Imbalance (OBI).
        
        OBI = (Bids - Asks) / (Bids + Asks)
        
        Returns:
            OBI в диапазоне [-1, 1] или None если нет данных
            Положительное значение = больше бидов (бычий)
            Отрицательное значение = больше асков (медвежий)
        """
        total_bids = self.get_total_bid_volume()
        total_asks = self.get_total_ask_volume()
        
        if total_bids == 0 and total_asks == 0:
            return None
        
        total = total_bids + total_asks
        if total == 0:
            return None
        
        return (total_bids - total_asks) / total
    
    def get_bid_ask_ratio(self) -> Optional[float]:
        """
        Получить отношение бидов к аскам.
        
        Returns:
            bids/asks или None если нет асков
        """
        total_asks = self.get_total_ask_volume()
        if total_asks == 0:
            return None
        
        total_bids = self.get_total_bid_volume()
        return total_bids / total_asks


class OrderBookManager:
    """
    Управление стаканами для нескольких символов.
    """
    
    def __init__(self):
        self.orderbooks: Dict[str, OrderBookCache] = {}
    
    def get_or_create(self, symbol: str, depth: int = 50) -> OrderBookCache:
        """Получить или создать стакан для символа."""
        if symbol not in self.orderbooks:
            self.orderbooks[symbol] = OrderBookCache(symbol, depth)
        return self.orderbooks[symbol]
    
    def update_snapshot(self, symbol: str, bids: List[List[float]], asks: List[List[float]]):
        """Обновить стакан из snapshot."""
        ob = self.get_or_create(symbol)
        ob.update_snapshot(bids, asks)
    
    def update_delta(self, symbol: str, bids: List[List[float]], asks: List[List[float]]):
        """Обновить стакан из delta."""
        ob = self.get_or_create(symbol)
        ob.update_delta(bids, asks)
    
    def get_obi(self, symbol: str) -> Optional[float]:
        """Получить OBI для символа."""
        if symbol not in self.orderbooks:
            return None
        return self.orderbooks[symbol].calculate_obi()
    
    def get_spread(self, symbol: str) -> Optional[float]:
        """Получить спред для символа."""
        if symbol not in self.orderbooks:
            return None
        return self.orderbooks[symbol].get_spread()
    
    def get_bid_ask_ratio(self, symbol: str) -> Optional[float]:
        """Получить отношение бидов к аскам для символа."""
        if symbol not in self.orderbooks:
            return None
        return self.orderbooks[symbol].get_bid_ask_ratio()

