"""
Range Trading Strategy - торговля в диапазоне между уровнями поддержки и сопротивления.
"""
import config
import pandas as pd
from typing import Dict, Optional, Any
from strategies.base_strategy import BaseStrategy
from strategies.analyzer import ManualTA
from strategies.market_regime import MarketRegimeDetector
from strategies.structural_levels import StructuralLevelsDetector
from core.risk_manager import RiskManager


class RangeTradingStrategy(BaseStrategy):
    """Стратегия торговли в диапазоне."""
    
    def __init__(self, exchange, signal_processor=None):
        """
        Инициализация Range Trading стратегии.
        
        Args:
            exchange: Exchange объект
            signal_processor: SignalProcessor (опционально, для фильтров)
        """
        self.exchange = exchange
        self.signal_processor = signal_processor
        self.regime_detector = MarketRegimeDetector(exchange) if getattr(config, 'MARKET_REGIME_ENABLED', True) else None
    
    def get_name(self) -> str:
        """Получить имя стратегии."""
        return 'range'
    
    async def analyze(self, symbol: str, exchange, orderbook_manager=None,
                     sliding_window=None, market_regime: Optional[Dict] = None,
                     current_price: Optional[float] = None) -> Optional[Dict[str, Any]]:
        """
        Анализ символа на возможность входа в диапазоне.
        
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
        # Проверяем наличие четкого диапазона
        if not self.regime_detector:
            return None
        
        range_info = await self.regime_detector.has_clear_range(
            symbol, exchange,
            lookback=getattr(config, 'RANGE_LOOKBACK', 50),
            min_width_pct=getattr(config, 'RANGE_MIN_WIDTH_PCT', 0.5)
        )
        
        if not range_info.get('has_range', False):
            return None
        
        support = range_info['support']
        resistance = range_info['resistance']
        price = range_info['current_price']
        distance_to_support = range_info['distance_to_support_pct']
        distance_to_resistance = range_info['distance_to_resistance_pct']
        entry_distance_pct = getattr(config, 'RANGE_ENTRY_DISTANCE_PCT', 0.1)
        
        # Определяем направление входа
        # Вход у поддержки (buy) или у сопротивления (sell)
        side = None
        entry_price = None
        
        # Проверяем близость к поддержке
        if distance_to_support <= entry_distance_pct:
            side = 'buy'
            entry_price = price
        # Проверяем близость к сопротивлению
        elif distance_to_resistance <= entry_distance_pct:
            side = 'sell'
            entry_price = price
        else:
            # Не достаточно близко к границам
            return None
        
        # Получаем свечи для расчета индикаторов
        try:
            candles = await exchange.fetch_ohlcv(
                symbol,
                timeframe=config.TIMEFRAME,
                limit=getattr(config, 'RANGE_LOOKBACK', 50)
            )
            if not candles:
                return None
            
            df = pd.DataFrame(candles, columns=['time', 'open', 'high', 'low', 'close', 'volume'])
            
            # Рассчитываем индикаторы
            rsi = ManualTA.calculate_rsi(df['close']).iloc[-1]
            atr = ManualTA.calculate_atr(df).iloc[-1]
            
            # Проверка RSI (для buy нужен перепроданный рынок, для sell - перекупленный)
            if side == 'buy' and rsi > getattr(config, 'MEAN_REVERSION_MAX_RSI', 75):
                return None  # Не перепродан
            if side == 'sell' and rsi < getattr(config, 'MEAN_REVERSION_MIN_RSI', 25):
                return None  # Не перекуплен
            
            # Получаем структурные уровни для расчета плана
            structural_levels = StructuralLevelsDetector.get_all_levels(
                df,
                lookback=getattr(config, 'RANGE_LOOKBACK', 50),
                swing_period=getattr(config, 'SWING_PERIOD', 3),
                num_volume_levels=getattr(config, 'VOLUME_LEVELS_COUNT', 5)
            )
            
            # Рассчитываем торговый план
            # Для buy: TP на сопротивлении, SL ниже поддержки
            # Для sell: TP на поддержке, SL выше сопротивления
            if side == 'buy':
                take_profit = resistance
                stop_loss = support - (atr * 0.5)  # Небольшой отступ от поддержки
            else:  # sell
                take_profit = support
                stop_loss = resistance + (atr * 0.5)  # Небольшой отступ от сопротивления
            
            # Проверка минимального R:R
            risk = abs(entry_price - stop_loss)
            reward = abs(take_profit - entry_price)
            if risk <= 0:
                return None
            
            rr = reward / risk
            min_rr = getattr(config, 'RANGE_MIN_RR', 1.5)
            if rr < min_rr:
                return None  # Недостаточный R:R
            
            risk_pct = (risk / entry_price) * 100
            
            plan = {
                'stop_loss': stop_loss,
                'take_profit': take_profit,
                'risk_pct': risk_pct,
                'plan_mode': 'range'
            }
            
            # Применяем фильтры через SignalProcessor (если доступен)
            # Для range trading используем более мягкие фильтры
            if self.signal_processor:
                # Проверяем базовые фильтры (спред, стакан)
                ob_ratio, bids_vol, spread = await self.signal_processor.microstructure.check_depth_and_spread(symbol)
                
                # Проверка спреда
                if config.CHECK_SPREAD and spread > config.MAX_SPREAD_PERCENT:
                    return None
                
                # Проверка стакана (более мягкая для range trading)
                obi_threshold = getattr(config, 'IMBALANCE_THRESHOLD', 1.1) * 0.9  # Снижаем на 10%
                if config.CHECK_ORDERBOOK and ob_ratio < obi_threshold:
                    return None
            
            return {
                'price': entry_price,
                'plan': plan,
                'strategy': 'range',
                'trigger': f'RANGE_{side.upper()}',
                'support': support,
                'resistance': resistance,
                'rsi': rsi,
                'atr': atr,
                'rr': rr,
                'distance_to_support_pct': distance_to_support,
                'distance_to_resistance_pct': distance_to_resistance
            }
        except Exception as e:
            if config.CONSOLE_LOG:
                from colorama import Fore, Style
                from core.logger import print
                print(f"{Fore.YELLOW}⚠️ Ошибка в Range Trading: {e}{Style.RESET_ALL}")
            return None

