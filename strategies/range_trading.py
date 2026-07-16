"""
Range Trading Strategy - торговля в диапазоне между уровнями поддержки и сопротивления.
"""

from typing import Any, Dict, Optional

import pandas as pd

import config
from core.risk_manager import RiskManager
from strategies.analyzer import ManualTA
from strategies.base_strategy import BaseStrategy
from strategies.market_regime import MarketRegimeDetector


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
        self.regime_detector = (
            MarketRegimeDetector(exchange) if getattr(config, "MARKET_REGIME_ENABLED", True) else None
        )
        # Причина последнего отказа от входа (для диагностики/телеметрии)
        self.last_reject_reason = None

    def get_name(self) -> str:
        """Получить имя стратегии."""
        return "range"

    def _check_swing_failure(
        self, df: pd.DataFrame, support: float, resistance: float, side: str, lookback: int = 3
    ) -> bool:
        """
        Проверяет наличие Swing Failure Pattern (SFP).

        SFP - это паттерн, когда цена пробивает уровень (собирает стопы),
        а затем возвращается и закрывается внутри диапазона.

        Args:
            df: DataFrame со свечами
            support: Уровень поддержки
            resistance: Уровень сопротивления
            side: 'buy' или 'sell'
            lookback: Количество свечей для проверки

        Returns:
            bool: True если SFP обнаружен
        """
        if len(df) < lookback + 1:
            return False

        # Берем последние N+1 свечей (N для проверки пробоя, 1 для текущей)
        recent_candles = df.tail(lookback + 1)

        if side == "buy":
            # Для buy: проверяем, что цена пробила support (low < support),
            # затем вернулась и закрылась выше support
            for i in range(len(recent_candles) - 1):
                candle = recent_candles.iloc[i]
                # Проверяем пробой поддержки (low пробил support вниз)
                if candle["low"] < support:
                    # Проверяем, что последующие свечи закрылись выше support
                    for j in range(i + 1, len(recent_candles)):
                        if recent_candles.iloc[j]["close"] > support:
                            # Текущая свеча должна закрыться выше support
                            current_close = recent_candles.iloc[-1]["close"]
                            if current_close > support:
                                return True
        else:  # sell
            # Для sell: цена пробила resistance вверх (high > resistance),
            # затем вернулась и закрылась ниже resistance
            for i in range(len(recent_candles) - 1):
                candle = recent_candles.iloc[i]
                if candle["high"] > resistance:
                    for j in range(i + 1, len(recent_candles)):
                        if recent_candles.iloc[j]["close"] < resistance:
                            current_close = recent_candles.iloc[-1]["close"]
                            if current_close < resistance:
                                return True

        return False

    async def analyze(
        self,
        symbol: str,
        exchange,
        orderbook_manager=None,
        sliding_window=None,
        market_regime: Optional[Dict] = None,
        current_price: Optional[float] = None,
    ) -> Optional[Dict[str, Any]]:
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

        trend_regime = (market_regime or {}).get("trend_regime") if market_regime else None
        range_info = await self.regime_detector.has_clear_range(
            symbol,
            exchange,
            lookback=getattr(config, "RANGE_LOOKBACK", 50),
            min_width_pct=getattr(config, "RANGE_MIN_WIDTH_PCT", 0.5),
            trend_regime=trend_regime,
        )

        if not range_info.get("has_range", False):
            self.last_reject_reason = "no_range"
            return None

        support = range_info["support"]
        resistance = range_info["resistance"]
        distance_to_support = range_info["distance_to_support_pct"]
        distance_to_resistance = range_info["distance_to_resistance_pct"]
        entry_distance_pct = getattr(config, "RANGE_ENTRY_DISTANCE_PCT", 0.1)

        # Определяем направление входа и цену входа у границы
        side = None
        entry_price = None
        offset_pct = getattr(config, "RANGE_ENTRY_OFFSET_PCT", 0.05) / 100.0

        if distance_to_support <= entry_distance_pct:
            side = "buy"
            # Вход чуть выше поддержки (внутрь диапазона)
            entry_price = support * (1 + offset_pct)
        elif distance_to_resistance <= entry_distance_pct:
            side = "sell"
            # Вход чуть ниже сопротивления (внутрь диапазона)
            entry_price = resistance * (1 - offset_pct)
        else:
            self.last_reject_reason = "not_near_boundary"
            return None

        # Получаем свечи для расчета индикаторов и проверки SFP
        try:
            candles = await exchange.fetch_ohlcv(
                symbol, timeframe=config.TIMEFRAME, limit=getattr(config, "RANGE_LOOKBACK", 50)
            )
            if not candles:
                return None

            df = pd.DataFrame(candles, columns=["time", "open", "high", "low", "close", "volume"])

            # Проверка SFP (Swing Failure Pattern) если включено
            use_sfp = getattr(config, "RANGE_USE_SFP", True)
            if use_sfp:
                sfp_lookback = getattr(config, "RANGE_SFP_LOOKBACK", 3)
                has_sfp = self._check_swing_failure(df, support, resistance, side, sfp_lookback)
                if not has_sfp:
                    # SFP не обнаружен, пропускаем вход
                    if config.CONSOLE_LOG:
                        from colorama import Fore, Style

                        from core.logger import print

                        print(
                            f"{Fore.LIGHTBLACK_EX}   ℹ️ Range {symbol}: SFP не обнаружен, пропускаю вход{Style.RESET_ALL}"
                        )
                    self.last_reject_reason = "no_sfp"
                    return None

            # Рассчитываем индикаторы
            rsi = ManualTA.calculate_rsi(df["close"]).iloc[-1]
            atr = ManualTA.calculate_atr(df).iloc[-1]

            # Проверка RSI (для buy нужен перепроданный рынок, для sell - перекупленный)
            if side == "buy" and rsi > getattr(config, "MEAN_REVERSION_MAX_RSI", 75):
                self.last_reject_reason = "rsi_not_oversold"
                return None  # Не перепродан
            if side == "sell" and rsi < getattr(config, "MEAN_REVERSION_MIN_RSI", 25):
                self.last_reject_reason = "rsi_not_overbought"
                return None  # Не перекуплен

            # Используем новый метод расчета плана из RiskManager
            plan = RiskManager.calculate_range_plan(
                price=entry_price, support=support, resistance=resistance, atr=atr, side=side
            )

            # Проверка минимального R:R по TP1 (достижимая цель) — risk_manager растягивает
            # именно tp1 под min_rr, а take_profit может оставаться на полной границе диапазона
            risk = abs(entry_price - plan["stop_loss"])
            reward = abs(plan.get("tp1", plan["take_profit"]) - entry_price)
            if risk <= 0:
                self.last_reject_reason = "zero_risk"
                return None

            rr = reward / risk
            min_rr = getattr(config, "RANGE_MIN_RR", 1.5)
            # Допуск на float-погрешность: risk_manager растягивает TP1 ровно до risk*min_rr,
            # а пересчёт reward/risk может дать 1.4999… и ложно отклонить пограничную сделку.
            if rr < min_rr - 1e-6:
                self.last_reject_reason = "low_rr"
                return None  # Недостаточный R:R

            # Применяем фильтры через SignalProcessor (если доступен)
            # Для range trading используем более мягкие фильтры
            if self.signal_processor:
                # Проверяем базовые фильтры (спред, стакан)
                ob_ratio, bids_vol, spread = await self.signal_processor.microstructure.check_depth_and_spread(symbol)

                # Проверка спреда
                if config.CHECK_SPREAD and spread > config.MAX_SPREAD_PERCENT:
                    self.last_reject_reason = "spread"
                    return None

                # Проверка стакана (более мягкая для range trading)
                obi_threshold = getattr(config, "IMBALANCE_THRESHOLD", 1.1) * 0.9  # Снижаем на 10%
                if config.CHECK_ORDERBOOK and ob_ratio < obi_threshold:
                    self.last_reject_reason = "obi"
                    return None

            # Формируем trigger message с учетом SFP
            trigger_msg = f"RANGE_{side.upper()}"
            if use_sfp and has_sfp:
                trigger_msg = f"RANGE_{side.upper()}_SFP"

            self.last_reject_reason = None
            return {
                "price": entry_price,
                "side": side,
                "plan": plan,
                "strategy": "range",
                "trigger": trigger_msg,
                "trigger_msg": trigger_msg,
                "support": support,
                "resistance": resistance,
                "mid_range": plan.get("mid_range", (support + resistance) / 2),
                "rsi": rsi,
                "atr": atr,
                "rr": rr,
                "distance_to_support_pct": distance_to_support,
                "distance_to_resistance_pct": distance_to_resistance,
                "sfp_detected": has_sfp if use_sfp else None,
            }
        except Exception as e:
            if config.CONSOLE_LOG:
                from colorama import Fore, Style

                from core.logger import print

                print(f"{Fore.YELLOW}⚠️ Ошибка в Range Trading: {e}{Style.RESET_ALL}")
            return None
