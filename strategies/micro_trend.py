"""
Micro-Trend Strategy - стратегия следования микро-трендам на малых таймфреймах.
"""
import config
import pandas as pd
from typing import Dict, Optional, Any
from strategies.base_strategy import BaseStrategy
from strategies.analyzer import ManualTA
from core.risk_manager import RiskManager


class MicroTrendStrategy(BaseStrategy):
    """Стратегия следования микро-трендам."""
    
    def __init__(self, exchange, signal_processor=None, sliding_window=None):
        """
        Инициализация Micro-Trend стратегии.
        
        Args:
            exchange: Exchange объект
            signal_processor: SignalProcessor (опционально, для фильтров)
            sliding_window: MultiSymbolSlidingWindow (опционально, для анализа объема)
        """
        self.exchange = exchange
        self.signal_processor = signal_processor
        self.sliding_window = sliding_window
    
    def get_name(self) -> str:
        """Получить имя стратегии."""
        return 'micro_trend'
    
    async def analyze(self, symbol: str, exchange, orderbook_manager=None,
                     sliding_window=None, market_regime: Optional[Dict] = None,
                     current_price: Optional[float] = None) -> Optional[Dict[str, Any]]:
        """
        Анализ символа на возможность входа по микро-тренду.
        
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
            # Используем малый таймфрейм для микро-трендов
            timeframe = getattr(config, 'MICRO_TREND_TIMEFRAME', '1m')
            ema_fast = getattr(config, 'MICRO_TREND_EMA_FAST', 9)
            ema_slow = getattr(config, 'MICRO_TREND_EMA_SLOW', 21)
            
            # Получаем свечи на малом таймфрейме
            candles = await exchange.fetch_ohlcv(
                symbol,
                timeframe=timeframe,
                limit=ema_slow + 10
            )
            if not candles or len(candles) < ema_slow:
                return None
            
            df = pd.DataFrame(candles, columns=['time', 'open', 'high', 'low', 'close', 'volume'])
            current_price = df['close'].iloc[-1] if current_price is None else current_price
            
            # Рассчитываем быструю и медленную EMA
            ema_fast_series = ManualTA.calculate_ema(df['close'], span=ema_fast)
            ema_slow_series = ManualTA.calculate_ema(df['close'], span=ema_slow)
            
            ema_fast_value = ema_fast_series.iloc[-1]
            ema_slow_value = ema_slow_series.iloc[-1]
            ema_fast_prev = ema_fast_series.iloc[-2] if len(ema_fast_series) > 1 else ema_fast_value
            ema_slow_prev = ema_slow_series.iloc[-2] if len(ema_slow_series) > 1 else ema_slow_value
            
            if pd.isna(ema_fast_value) or pd.isna(ema_slow_value):
                return None
            
            # Проверяем пересечение EMA (золотой крест / смертельный крест)
            # Золотой крест: быстрая EMA пересекает медленную снизу вверх (buy)
            # Смертельный крест: быстрая EMA пересекает медленную сверху вниз (sell)
            golden_cross = ema_fast_prev <= ema_slow_prev and ema_fast_value > ema_slow_value
            death_cross = ema_fast_prev >= ema_slow_prev and ema_fast_value < ema_slow_value
            
            if not golden_cross and not death_cross:
                return None  # Нет пересечения
            
            side = 'buy' if golden_cross else 'sell'
            
            # Проверка объема (объем должен быть выше среднего)
            if sliding_window:
                import time
                current_time = time.time()
                current_volume = sliding_window.get_volume(symbol, current_time)
                # Получаем средний объем за период
                volumes = [v for _, v in sliding_window.get_all_volumes(current_time).items() if v > 0]
                if volumes:
                    avg_volume = sum(volumes) / len(volumes)
                    min_volume_ratio = getattr(config, 'MICRO_TREND_MIN_VOLUME_RATIO', 1.2)
                    if current_volume < avg_volume * min_volume_ratio:
                        return None  # Объем недостаточен
            else:
                # Fallback: проверяем объем на свечах
                avg_volume = df['volume'].rolling(ema_slow).mean().iloc[-1]
                current_volume = df['volume'].iloc[-1]
                min_volume_ratio = getattr(config, 'MICRO_TREND_MIN_VOLUME_RATIO', 1.2)
                if current_volume < avg_volume * min_volume_ratio:
                    return None  # Объем недостаточен
            
            # Получаем свечи на основном таймфрейме для расчета ATR
            main_candles = await exchange.fetch_ohlcv(
                symbol,
                timeframe=config.TIMEFRAME,
                limit=50
            )
            if main_candles:
                main_df = pd.DataFrame(main_candles, columns=['time', 'open', 'high', 'low', 'close', 'volume'])
                atr = ManualTA.calculate_atr(main_df).iloc[-1]
            else:
                atr = ManualTA.calculate_atr(df).iloc[-1]
            
            # Рассчитываем торговый план
            atr_multiplier = getattr(config, 'MICRO_TREND_ATR_MULTIPLIER', 1.5)
            
            if side == 'buy':
                take_profit = current_price + (atr * atr_multiplier)
                stop_loss = current_price - (atr * atr_multiplier)
            else:  # sell
                take_profit = current_price - (atr * atr_multiplier)
                stop_loss = current_price + (atr * atr_multiplier)
            
            risk = abs(current_price - stop_loss)
            risk_pct = (risk / current_price) * 100 if current_price > 0 else 0.0
            
            plan = {
                'stop_loss': stop_loss,
                'take_profit': take_profit,
                'risk_pct': risk_pct,
                'plan_mode': 'micro_trend'
            }
            
            # Применяем фильтры через SignalProcessor (если доступен)
            # Для micro trend используем более мягкие фильтры
            if self.signal_processor:
                ob_ratio, bids_vol, spread = await self.signal_processor.microstructure.check_depth_and_spread(symbol)
                
                # Проверка спреда
                if config.CHECK_SPREAD and spread > config.MAX_SPREAD_PERCENT * 1.5:  # Более мягкий порог
                    return None
                
                # Проверка стакана (более мягкая для micro trend)
                obi_threshold = getattr(config, 'IMBALANCE_THRESHOLD', 1.1) * 0.9  # Снижаем на 10%
                if config.CHECK_ORDERBOOK and ob_ratio < obi_threshold:
                    return None
            
            # Логируем успешный сигнал
            if config.CONSOLE_LOG:
                from colorama import Fore, Style
                from core.logger import print
                cross_type_str = 'Golden Cross' if golden_cross else 'Death Cross'
                print(f"{Fore.CYAN}📈 Micro-Trend: {symbol} | {cross_type_str} | EMA Fast: {ema_fast_value:.6f} | EMA Slow: {ema_slow_value:.6f} | Side: {side.upper()}{Style.RESET_ALL}")
            
            return {
                'price': current_price,
                'plan': plan,
                'strategy': 'micro_trend',
                'trigger_msg': f'MT_{side.upper()}',
                'trigger': f'MICRO_{side.upper()}',
                'ema_fast': ema_fast_value,
                'ema_slow': ema_slow_value,
                'atr': atr,
                'cross_type': 'golden' if golden_cross else 'death'
            }
        except Exception as e:
            if config.CONSOLE_LOG:
                from colorama import Fore, Style
                from core.logger import print
                print(f"{Fore.YELLOW}⚠️ Ошибка в Micro-Trend: {e}{Style.RESET_ALL}")
            return None

