"""
Entry Optimizer - оптимизация точки входа через ожидание pullback к EMA.
"""
import asyncio
import time
import pandas as pd
from typing import Optional, Dict
import config
from strategies.analyzer import ManualTA


class EntryOptimizer:
    """
    Оптимизатор точки входа через ожидание pullback к краткосрочной EMA.
    """
    
    def __init__(self, exchange):
        self.exchange = exchange
    
    async def get_pullback_target(self, symbol: str, timeframe: str = '1m', 
                                  ema_period: int = 20) -> Optional[float]:
        """
        Получить цену EMA на младшем ТФ как цель для pullback.
        
        Args:
            symbol: Символ для анализа
            timeframe: Таймфрейм для pullback (1m или 3m)
            ema_period: Период EMA
            
        Returns:
            Цена EMA или None если не удалось получить
        """
        try:
            candles = await self.exchange.fetch_ohlcv(symbol, timeframe=timeframe, limit=100)
            if not candles or len(candles) < ema_period:
                return None
            
            df = pd.DataFrame(candles, columns=['time', 'open', 'high', 'low', 'close', 'volume'])
            ema = ManualTA.calculate_ema(df['close'], span=ema_period).iloc[-1]
            
            if pd.isna(ema) or ema <= 0:
                return None
            
            return float(ema)
        except Exception:
            return None
    
    def calculate_entry_quality(self, ideal_price: float, actual_price: float) -> float:
        """
        Рассчитать качество входа от 0 до 1 (1 = идеальный вход).
        
        Args:
            ideal_price: Идеальная цена входа (например, EMA)
            actual_price: Фактическая цена входа
            
        Returns:
            Качество входа от 0 до 1
        """
        if ideal_price <= 0:
            return 0.5  # Если нет идеальной цены, среднее качество
        
        # Вычисляем отклонение в процентах
        deviation_pct = abs((actual_price - ideal_price) / ideal_price) * 100
        
        # Максимальное допустимое отклонение (из конфига)
        max_distance_pct = getattr(config, 'PULLBACK_MAX_DISTANCE_PCT', 0.5)
        
        # Качество обратно пропорционально отклонению
        # Если отклонение = 0% -> качество = 1.0
        # Если отклонение >= max_distance_pct -> качество = 0.0
        if deviation_pct >= max_distance_pct:
            quality = 0.0
        else:
            quality = 1.0 - (deviation_pct / max_distance_pct)
        
        return max(0.0, min(1.0, quality))
    
    async def wait_for_pullback_entry(self, symbol: str, ideal_price: float, 
                                      current_price: float,
                                      timeout_seconds: int = 60,
                                      timeframe: str = '1m',
                                      ema_period: int = 20,
                                      check_interval: float = 1.0) -> Optional[float]:
        """
        Ожидать откат к EMA на младшем ТФ.
        
        Args:
            symbol: Символ для мониторинга
            ideal_price: Идеальная цена входа (например, текущая цена сигнала)
            current_price: Текущая цена
            timeout_seconds: Максимальное время ожидания
            timeframe: Таймфрейм для pullback
            ema_period: Период EMA
            check_interval: Интервал проверки цены в секундах
            
        Returns:
            Цена входа или None если timeout
        """
        start_time = time.time()
        best_price = current_price
        ema_target = None
        
        # Получаем EMA как цель для pullback
        ema_target = await self.get_pullback_target(symbol, timeframe, ema_period)
        
        # Если текущая цена уже ниже или близка к EMA, можно входить сразу
        if ema_target and current_price <= ema_target * 1.001:  # В пределах 0.1%
            return current_price
        
        # Если текущая цена выше EMA, ждем отката
        if ema_target and current_price > ema_target:
            max_distance_pct = getattr(config, 'PULLBACK_MAX_DISTANCE_PCT', 0.5) / 100
            target_range = ema_target * (1 + max_distance_pct)
            
            while time.time() - start_time < timeout_seconds:
                try:
                    # Получаем текущую цену
                    ticker = await self.exchange.fetch_ticker(symbol)
                    current = ticker['last']
                    
                    # Обновляем лучшую цену (ближе к EMA)
                    if current <= target_range:
                        if ema_target and current >= ema_target:
                            # Цена в допустимом диапазоне
                            return current
                        elif current < best_price:
                            # Цена улучшилась (ближе к EMA)
                            best_price = current
                    
                    # Если цена достигла EMA или ниже
                    if ema_target and current <= ema_target * 1.001:
                        return current
                    
                    await asyncio.sleep(check_interval)
                except Exception:
                    # При ошибке продолжаем ожидание
                    await asyncio.sleep(check_interval)
                    continue
        
        # Timeout: возвращаем лучшую цену или текущую
        return best_price if best_price < current_price else current_price



