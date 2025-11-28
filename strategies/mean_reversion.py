"""
Mean Reversion Strategy - стратегия отката к среднему значению.
"""
import config
import pandas as pd
import numpy as np
from typing import Dict, Optional, Any
from strategies.base_strategy import BaseStrategy
from strategies.analyzer import ManualTA
from core.risk_manager import RiskManager


class MeanReversionStrategy(BaseStrategy):
    """Стратегия отката к среднему значению."""
    
    def __init__(self, exchange, signal_processor=None):
        """
        Инициализация Mean Reversion стратегии.
        
        Args:
            exchange: Exchange объект
            signal_processor: SignalProcessor (опционально, для фильтров)
        """
        self.exchange = exchange
        self.signal_processor = signal_processor
    
    def get_name(self) -> str:
        """Получить имя стратегии."""
        return 'mean_reversion'
    
    async def analyze(self, symbol: str, exchange, orderbook_manager=None,
                     sliding_window=None, market_regime: Optional[Dict] = None,
                     current_price: Optional[float] = None) -> Optional[Dict[str, Any]]:
        """
        Анализ символа на возможность входа по mean reversion.
        
        Args:
            symbol: Символ для анализа
            exchange: Exchange объект
            orderbook_manager: OrderBookManager (опционально)
            sliding_window: MultiSymbolSlidingWindow (опционально)
            market_regime: Данные о режиме рынка (опционально)
            current_price: Текущая цена (опционально)
            
        Returns:
            dict или None: контекст для сделки
        """
        try:
            # Получаем свечи
            lookback = getattr(config, 'MEAN_REVERSION_LOOKBACK', 20)
            candles = await exchange.fetch_ohlcv(
                symbol,
                timeframe=config.TIMEFRAME,
                limit=lookback + 10
            )
            if not candles or len(candles) < lookback:
                return None
            
            df = pd.DataFrame(candles, columns=['time', 'open', 'high', 'low', 'close', 'volume'])
            
            # Рассчитываем EMA и стандартное отклонение
            ema = ManualTA.calculate_ema(df['close'], span=lookback).iloc[-1]
            std = df['close'].rolling(lookback).std().iloc[-1]
            current_price = df['close'].iloc[-1] if current_price is None else current_price
            rsi = ManualTA.calculate_rsi(df['close']).iloc[-1]
            atr = ManualTA.calculate_atr(df).iloc[-1]
            
            if pd.isna(ema) or pd.isna(std) or std == 0:
                return None
            
            # Рассчитываем отклонение от среднего
            deviation = abs(current_price - ema) / std
            deviation_threshold = getattr(config, 'MEAN_REVERSION_DEVIATION', 2.0)
            
            # Проверяем, достаточно ли отклонение
            if deviation < deviation_threshold:
                return None
            
            # Определяем направление (ожидаем откат к среднему)
            side = 'buy' if current_price < ema else 'sell'
            
            # Проверка RSI для подтверждения
            max_rsi = getattr(config, 'MEAN_REVERSION_MAX_RSI', 75)
            min_rsi = getattr(config, 'MEAN_REVERSION_MIN_RSI', 25)
            
            if side == 'buy' and rsi > min_rsi:
                return None  # Не перепродан
            if side == 'sell' and rsi < max_rsi:
                return None  # Не перекуплен
            
            # Рассчитываем торговый план
            atr_multiplier = getattr(config, 'MEAN_REVERSION_ATR_MULTIPLIER', 1.5)
            plan = RiskManager.calculate_mean_reversion_plan(
                current_price, ema, atr, side, atr_multiplier
            )
            
            # Проверка минимального R:R
            min_rr = getattr(config, 'MEAN_REVERSION_MIN_RR', 1.2)
            risk = abs(current_price - plan['stop_loss'])
            reward = abs(plan['take_profit'] - current_price)
            if risk <= 0:
                return None
            
            rr = reward / risk
            if rr < min_rr:
                return None  # Недостаточный R:R
            
            # Применяем фильтры через SignalProcessor (если доступен)
            # Для mean reversion используем более мягкие фильтры
            if self.signal_processor:
                ob_ratio, bids_vol, spread = await self.signal_processor.microstructure.check_depth_and_spread(symbol)
                
                # Проверка спреда
                if config.CHECK_SPREAD and spread > config.MAX_SPREAD_PERCENT * 1.5:  # Более мягкий порог
                    return None
                
                # Проверка стакана (более мягкая для mean reversion)
                obi_threshold = getattr(config, 'IMBALANCE_THRESHOLD', 1.1) * 0.85  # Снижаем на 15%
                if config.CHECK_ORDERBOOK and ob_ratio < obi_threshold:
                    return None
            
            # Логируем успешный сигнал
            if config.CONSOLE_LOG:
                from colorama import Fore, Style
                from core.logger import print
                print(f"{Fore.CYAN}🔄 Mean Reversion: {symbol} | Отклонение: {deviation:.2f}σ | RSI: {rsi:.1f} | R:R: {rr:.2f} | Side: {side.upper()}{Style.RESET_ALL}")
            
            return {
                'price': current_price,
                'plan': plan,
                'strategy': 'mean_reversion',
                'trigger_msg': f'MR_{side.upper()}',
                'trigger': f'MEAN_REV_{side.upper()}',
                'deviation': deviation,
                'rsi': rsi,
                'atr': atr,
                'ema': ema,
                'rr': rr
            }
        except Exception as e:
            if config.CONSOLE_LOG:
                from colorama import Fore, Style
                from core.logger import print
                print(f"{Fore.YELLOW}⚠️ Ошибка в Mean Reversion: {e}{Style.RESET_ALL}")
            return None

