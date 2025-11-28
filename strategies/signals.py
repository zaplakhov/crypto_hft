"""
Signal Processing - логика принятия решений и фильтры.
Портировано из main.py analyze_full_context и check_global_trend.
"""
import os
import json
import time
import aiohttp
import pandas as pd
import config
from typing import Dict, Optional, Tuple, List
from strategies.analyzer import ManualTA
from core.risk_manager import RiskManager
from data.orderbook import OrderBookManager
from strategies.market_regime import MarketRegimeDetector
from strategies.structural_levels import StructuralLevelsDetector


class SupplyMonitor:
    """Мониторинг инфляции токенов через CoinGecko."""
    
    def __init__(self):
        self.file = config.SUPPLY_FILE
        self.data = self._load_data()
        self.id_map = {
            'WIF': 'dogwifhat', 'RNDR': 'render-token', 'MNT': 'mantle', 'PEPE': 'pepe',
            'BONK': 'bonk', 'FLOKI': 'floki', 'SHIB': 'shiba-inu', 'DOGE': 'dogecoin',
            'ARB': 'arbitrum', 'OP': 'optimism', 'SUI': 'sui', 'APT': 'aptos',
        }

    def _load_data(self):
        if os.path.exists(self.file):
            try:
                with open(self.file, 'r') as f: 
                    return json.load(f)
            except: 
                return {}
        return {}

    def _save_data(self):
        with open(self.file, 'w') as f:
            json.dump(self.data, f, indent=4)

    def get_cg_id(self, symbol):
        clean_symbol = symbol.split('/')[0]
        return self.id_map.get(clean_symbol, clean_symbol.lower())

    async def check_inflation(self, symbol):
        """Проверить инфляцию токена."""
        if not config.CHECK_SUPPLY: 
            return True, "Disabled"
        if config.TESTNET_MODE: 
            return True, "Testnet Skip"
        
        cg_id = self.get_cg_id(symbol)
        url = f"https://api.coingecko.com/api/v3/coins/{cg_id}?localization=false&tickers=false&market_data=true&community_data=false&developer_data=false"
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, timeout=5) as response:
                    if response.status != 200: 
                        return True, "CG Error"
                    data = await response.json()
                    if 'market_data' not in data or 'circulating_supply' not in data['market_data']: 
                        return True, "No Data"
                    
                    current_supply = data['market_data']['circulating_supply']
                    if not current_supply: 
                        return True, "Zero Supply"
                    
                    clean_symbol = symbol.split(':')[0]
                    last_check = self.data.get(clean_symbol)
                    result = True
                    msg = "OK"

                    if last_check:
                        if (time.time() - last_check['timestamp']) > 43200: 
                            supply_change_pct = ((current_supply - last_check['supply']) / last_check['supply']) * 100
                            if supply_change_pct > config.MAX_SUPPLY_INFLATION:
                                result = False
                                msg = f"INFLATION +{supply_change_pct:.2f}%"
                                if config.CONSOLE_LOG:
                                    from colorama import Fore, Style
                                    from core.logger import print
                                    print(f"{Fore.RED}🚫 {clean_symbol} Supply Spike: {last_check['supply']:,.0f} -> {current_supply:,.0f}{Style.RESET_ALL}")
                            else:
                                self.data[clean_symbol] = {'supply': current_supply, 'timestamp': time.time()}
                                self._save_data()
                    else:
                        self.data[clean_symbol] = {'supply': current_supply, 'timestamp': time.time()}
                        self._save_data()

                    return result, msg
        except Exception: 
            return True, "Check Error"


class MarketMicrostructure:
    """Анализ микроструктуры рынка (стакан, спред)."""
    
    def __init__(self, exchange=None, orderbook_manager: Optional[OrderBookManager] = None):
        self.exchange = exchange
        self.orderbook_manager = orderbook_manager
    
    async def check_depth_and_spread(self, symbol):
        """
        Проверить глубину стакана и спред.
        
        Returns:
            tuple: (ob_ratio, bids_vol, spread_pct)
        """
        if not config.CHECK_SPREAD and not config.CHECK_ORDERBOOK:
            return 2.0, 100000, 0.01 

        # Использовать OrderBookManager если доступен (WebSocket режим)
        if self.orderbook_manager:
            ob_ratio = self.orderbook_manager.get_bid_ask_ratio(symbol)
            spread = self.orderbook_manager.get_spread(symbol)
            
            if ob_ratio is None or spread is None:
                return 0, 0, 999
            
            ob = self.orderbook_manager.get_or_create(symbol)
            bids_vol = ob.get_total_bid_volume()
            
            return ob_ratio, bids_vol, spread

        # Fallback на REST API через exchange
        if self.exchange:
            try:
                ob = await self.exchange.fetch_order_book(symbol, limit=config.ORDERBOOK_DEPTH)
                if not ob['bids'] or not ob['asks']: 
                    return 0, 0, 999 
                best_bid = ob['bids'][0][0]
                best_ask = ob['asks'][0][0]
                spread_pct = ((best_ask - best_bid) / best_ask) * 100
                bids_vol = sum([x[1] for x in ob['bids']])
                asks_vol = sum([x[1] for x in ob['asks']])
                ratio = bids_vol / asks_vol if asks_vol > 0 else 0
                return ratio, bids_vol, spread_pct
            except Exception: 
                return 0, 0, 999
        
        return 0, 0, 999


class SignalProcessor:
    """Обработка сигналов с применением всех фильтров."""
    
    def __init__(self, exchange, orderbook_manager: Optional[OrderBookManager] = None):
        self.exchange = exchange
        self.orderbook_manager = orderbook_manager
        self.microstructure = MarketMicrostructure(exchange, orderbook_manager)
        self.supply_monitor = SupplyMonitor()
        self.regime_detector = MarketRegimeDetector(exchange) if getattr(config, 'MARKET_REGIME_ENABLED', True) else None
    
    async def check_global_trend(self, symbol, timeframes: List[str] = None):
        """
        Проверить глобальный тренд через EMA200 по нескольким таймфреймам.
        
        Args:
            symbol: Символ для анализа
            timeframes: Список таймфреймов для анализа (по умолчанию ['1h', '4h'])
        
        Returns:
            dict: {
                'trend_1h': {'is_uptrend': bool, 'ema_value': float, 'strength': float},
                'trend_4h': {'is_uptrend': bool, 'ema_value': float, 'strength': float},
                'trend_1d': {'is_uptrend': bool, 'ema_value': float, 'strength': float},  # опционально
                'overall_trend': str  # 'BULLISH' / 'BEARISH' / 'NEUTRAL'
            }
        """
        if not config.CHECK_TREND:
            return {
                'trend_1h': {'is_uptrend': True, 'ema_value': 0.0, 'strength': 0.0},
                'trend_4h': {'is_uptrend': True, 'ema_value': 0.0, 'strength': 0.0},
                'overall_trend': 'NEUTRAL'
            }
        
        if timeframes is None:
            timeframes = ['1h', '4h']
        
        result = {}
        trend_scores = []
        
        for tf in timeframes:
            try:
                candles = await self.exchange.fetch_ohlcv(
                    symbol,
                    timeframe=tf,
                    limit=300
                )
                if not candles or len(candles) < 50:
                    continue
                
                df = pd.DataFrame(
                    candles,
                    columns=['time', 'open', 'high', 'low', 'close', 'volume']
                )
                
                ema_200 = ManualTA.calculate_ema(df['close'], span=config.EMA_PERIOD).iloc[-1]
                current_price = df['close'].iloc[-1]
                
                if pd.isna(ema_200) or ema_200 == 0:
                    continue
                
                is_uptrend = current_price > ema_200
                
                # Расчет силы тренда (расстояние от EMA в процентах)
                distance_pct = abs((current_price - ema_200) / ema_200 * 100)
                strength = min(1.0, distance_pct / 10.0)  # Нормализация до 0-1
                
                trend_key = f'trend_{tf}'
                result[trend_key] = {
                    'is_uptrend': is_uptrend,
                    'ema_value': float(ema_200),
                    'strength': float(strength)
                }
                
                # Для агрегации: +1 за бычий тренд, -1 за медвежий
                trend_scores.append(1.0 if is_uptrend else -1.0)
                
            except Exception:
                continue
        
        # Определение общего тренда
        if not trend_scores:
            overall_trend = 'NEUTRAL'
        else:
            avg_score = sum(trend_scores) / len(trend_scores)
            if avg_score > 0.3:
                overall_trend = 'BULLISH'
            elif avg_score < -0.3:
                overall_trend = 'BEARISH'
            else:
                overall_trend = 'NEUTRAL'
        
        result['overall_trend'] = overall_trend
        
        # Если нет данных по конкретным ТФ, заполняем дефолтными значениями
        for tf in timeframes:
            trend_key = f'trend_{tf}'
            if trend_key not in result:
                result[trend_key] = {
                    'is_uptrend': True,
                    'ema_value': 0.0,
                    'strength': 0.0
                }
        
        return result
    
    async def analyze_full_context(self, symbol: str, percentage: float, 
                                   dynamic_blacklist: Optional[Dict] = None,
                                   zscore: Optional[float] = None) -> Tuple[Optional[Dict], str]:
        """
        Полный анализ контекста для принятия решения о сделке.
        
        Args:
            symbol: Символ для анализа
            percentage: Изменение цены в процентах
            dynamic_blacklist: Словарь с временными метками блокировки символов
            zscore: Z-Score сигнала (опционально)
            
        Returns:
            tuple: (context_dict или None, reason: str)
        """
        # Словари для детального логирования
        filter_results = {}
        rejection_reasons = []
        
        # Проверка blacklist
        if dynamic_blacklist and symbol in dynamic_blacklist:
            if time.time() < dynamic_blacklist[symbol]:
                rejection_reasons.append("In Penalty Box")
                return None, "In Penalty Box"
            else:
                del dynamic_blacklist[symbol]

        # Определение режима рынка (если включено)
        market_regime = None
        if self.regime_detector:
            try:
                market_regime = await self.regime_detector.detect_regime(
                    symbol, self.exchange, timeframes=['1h', '4h']
                )
            except Exception:
                pass

        # Проверка микроструктуры
        ob_ratio, bids_vol, spread = await self.microstructure.check_depth_and_spread(symbol)
        filter_results['ob_ratio'] = ob_ratio
        filter_results['spread'] = spread
        filter_results['percentage'] = percentage
        
        is_safe, reason = RiskManager.check_scam_protection(percentage, spread)
        filter_results['scam_protection'] = {'passed': is_safe, 'reason': reason}
        if not is_safe: 
            rejection_reasons.append(reason)
            return None, reason

        # Адаптивный порог OBI в зависимости от режима рынка и Flat Mode
        obi_threshold = config.IMBALANCE_THRESHOLD
        flat_mode_active = False
        
        if market_regime:
            regime_type = market_regime.get('regime', '')
            trend_regime = market_regime.get('trend_regime', '')
            
            # Flat Mode: специальная логика для флэта с сильными всплесками
            if getattr(config, 'FLAT_MODE_ENABLED', True) and (regime_type == 'FLAT' or trend_regime == 'FLAT'):
                flat_zscore_threshold = getattr(config, 'FLAT_ZSCORE_THRESHOLD', 4.0)
                if zscore and zscore >= flat_zscore_threshold:
                    flat_mode_active = True
                    # Используем минимальный OBI для флэта
                    obi_threshold = getattr(config, 'FLAT_OBI_THRESHOLD', 1.0)
                elif zscore and zscore >= 3.0:
                    # Ослабляем требования для средних всплесков во флэте
                    obi_threshold = max(1.0, obi_threshold * 0.95)  # Снижаем на 5%
            
            # В сильном тренде ослабляем требования к OBI
            if not flat_mode_active and regime_type in ['TRENDING_UP', 'TRENDING_DOWN']:
                obi_threshold = max(1.0, obi_threshold * 0.9)  # Снижаем на 10%
            # Во флэте без Flat Mode усиливаем требования
            elif not flat_mode_active and regime_type == 'FLAT':
                obi_threshold = obi_threshold * 1.2  # Увеличиваем на 20%

        # Проверка дисбаланса стакана
        filter_results['obi_check'] = {
            'enabled': config.CHECK_ORDERBOOK,
            'ob_ratio': ob_ratio,
            'threshold': obi_threshold,
            'passed': not config.CHECK_ORDERBOOK or ob_ratio >= obi_threshold
        }
        if config.CHECK_ORDERBOOK and ob_ratio < obi_threshold:
            rejection_reasons.append(f"OB Bearish ({ob_ratio:.2f} < {obi_threshold:.2f})")
            return None, f"OB Bearish ({ob_ratio:.2f})"

        # Проверка тренда (мульти-таймфрейм)
        trend_data = await self.check_global_trend(symbol, timeframes=['1h', '4h'])
        
        # Проверка дневного тренда (если включено) с условным bypass
        daily_trend_bypass = False
        if zscore and zscore >= getattr(config, 'DAILY_TREND_BYPASS_ZSCORE', 4.0):
            daily_trend_bypass = True
        if flat_mode_active:
            daily_trend_bypass = True
        
        if getattr(config, 'CHECK_DAILY_TREND', True) and not daily_trend_bypass:
            try:
                ema_1d = await ManualTA.get_ema_mtf(self.exchange, symbol, ['1d'], period=config.EMA_PERIOD)
                if '1d' in ema_1d:
                    candles_1d = await self.exchange.fetch_ohlcv(symbol, timeframe='1d', limit=1)
                    if candles_1d:
                        current_price = candles_1d[-1][4]  # close price
                        ema_1d_value = ema_1d['1d']
                        reject_against_daily = getattr(config, 'REJECT_AGAINST_DAILY_TREND', True)
                        warn_only = getattr(config, 'DAILY_TREND_WARN_ONLY', False)
                        
                        if current_price < ema_1d_value:
                            filter_results['daily_trend'] = {
                            'price': current_price,
                            'ema_1d': ema_1d_value,
                            'is_above_ema': current_price >= ema_1d_value,
                            'bypass': daily_trend_bypass
                        }
                        if current_price < ema_1d_value:
                            if reject_against_daily and not warn_only:
                                rejection_reasons.append(f"Against Daily Trend (Price {current_price:.6f} < EMA200 1d {ema_1d_value:.6f})")
                                return None, f"Against Daily Trend (Price < EMA200 1d)"
                            # Если warn_only=True, только предупреждаем, но не отклоняем
            except Exception:
                pass
        
        # Проверка 4h тренда
        if getattr(config, 'CHECK_4H_TREND', True):
            trend_4h = trend_data.get('trend_4h', {})
            if not trend_4h.get('is_uptrend', True):
                # Ослабляем сигнал, но не отклоняем полностью
                pass  # Можно добавить снижение score в будущем

        # Общая проверка тренда (с bypass для Flat Mode)
        overall_trend = trend_data.get('overall_trend', 'NEUTRAL')
        filter_results['trend_check'] = {
            'overall_trend': overall_trend,
            'trend_data': trend_data,
            'flat_mode_active': flat_mode_active,
            'flat_ignore_trend': flat_mode_active and getattr(config, 'FLAT_IGNORE_TREND_CHECK', True)
        }
        if overall_trend == 'BEARISH':
            # В Flat Mode с сильным всплеском разрешаем вход даже при BEARISH тренде
            if not (flat_mode_active and getattr(config, 'FLAT_IGNORE_TREND_CHECK', True)):
                rejection_reasons.append(f"Bearish Trend")
                return None, f"Bearish Trend"

        # Получение свечей для TA
        candles = await self.exchange.fetch_ohlcv(
            symbol,
            timeframe=config.TIMEFRAME,
            limit=config.LOOKBACK_CANDLES
        )
        if not candles: 
            return None, "No Data"
        df = pd.DataFrame(candles, columns=['time', 'open', 'high', 'low', 'close', 'volume'])
        
        # Расчет индикаторов
        rsi = ManualTA.calculate_rsi(df['close']).iloc[-1]
        atr = ManualTA.calculate_atr(df).iloc[-1]
        price = df['close'].iloc[-1]
        
        # Адаптивный порог RSI в зависимости от режима рынка и Flat Mode
        rsi_limit = config.RSI_LIMIT
        if market_regime:
            regime_type = market_regime.get('regime', '')
            trend_regime = market_regime.get('trend_regime', '')
            
            # Flat Mode: используем специальный RSI лимит
            if flat_mode_active:
                rsi_limit = getattr(config, 'FLAT_RSI_LIMIT', 75)
            # В сильном тренде ослабляем требования к RSI
            elif regime_type in ['TRENDING_UP', 'TRENDING_DOWN'] or trend_regime in ['TRENDING_UP', 'TRENDING_DOWN']:
                rsi_limit = getattr(config, 'TREND_RSI_LIMIT_LOOSE', 75)
            # Во флэте без Flat Mode ужесточаем требования
            elif regime_type == 'FLAT' or trend_regime == 'FLAT':
                rsi_limit = getattr(config, 'FLAT_RSI_LIMIT_STRICT', 65)
        
        # Проверка RSI
        filter_results['rsi_check'] = {
            'enabled': config.CHECK_RSI,
            'rsi': rsi,
            'limit': rsi_limit,
            'passed': not config.CHECK_RSI or rsi <= rsi_limit
        }
        if config.CHECK_RSI and rsi > rsi_limit: 
            rejection_reasons.append(f"RSI Overheated ({rsi:.1f} > {rsi_limit})")
            return None, f"RSI Overheated ({rsi:.1f} > {rsi_limit})"

        # Проверка инфляции
        is_supply_safe, supply_msg = await self.supply_monitor.check_inflation(symbol)
        filter_results['supply_check'] = {'passed': is_supply_safe, 'reason': supply_msg}
        if not is_supply_safe: 
            rejection_reasons.append(supply_msg)
            return None, supply_msg

        # Адаптивный ATR multiplier в зависимости от волатильности
        atr_multiplier = config.ATR_MULTIPLIER
        if market_regime:
            volatility_regime = market_regime.get('volatility_regime', '')
            if volatility_regime == 'HIGH_VOLATILITY':
                atr_multiplier = getattr(config, 'HIGH_VOL_ATR_MULTIPLIER', 3.0)
            elif volatility_regime == 'LOW_VOLATILITY':
                atr_multiplier = getattr(config, 'LOW_VOL_ATR_MULTIPLIER', 2.0)

        # Определение структурных уровней (если включено)
        structural_levels = None
        plan_mode = 'atr'
        multi_tp = False
        
        if getattr(config, 'STRUCTURAL_PLAN_ENABLED', True):
            try:
                structural_levels = StructuralLevelsDetector.get_all_levels(
                    df,
                    lookback=getattr(config, 'SWING_LOOKBACK', 50),
                    swing_period=getattr(config, 'SWING_PERIOD', 3),
                    num_volume_levels=getattr(config, 'VOLUME_LEVELS_COUNT', 5)
                )
                plan_mode = getattr(config, 'STRUCTURAL_PLAN_MODE', 'hybrid')
            except Exception:
                # Если ошибка при определении структурных уровней, используем ATR
                structural_levels = None
                plan_mode = 'atr'
        
        # Определение использования многоступенчатого TP
        multi_tp = getattr(config, 'MULTI_TP_ENABLED', True)

        # Расчет торгового плана с адаптивным ATR multiplier и структурными уровнями
        plan = RiskManager.calculate_trade_plan(
            price, 
            atr, 
            atr_multiplier=atr_multiplier,
            plan_mode=plan_mode,
            structural_levels=structural_levels,
            multi_tp=multi_tp
        )

        # Добавляем информацию о фильтрах в контекст
        filter_results['zscore'] = zscore
        filter_results['market_regime'] = market_regime.get('regime', 'UNKNOWN') if market_regime else 'UNKNOWN'
        filter_results['flat_mode_active'] = flat_mode_active
        
        return {
            'price': price,
            'rsi': rsi,
            'atr': atr,
            'ob_ratio': ob_ratio,
            'spread': spread,
            'plan': plan,
            'market_regime': market_regime.get('regime', 'UNKNOWN') if market_regime else 'UNKNOWN',
            'trend_data': trend_data,
            'structural_levels': structural_levels,
            'zscore': zscore,
            'flat_mode_active': flat_mode_active,
            'filter_results': filter_results,
            'rejection_reasons': rejection_reasons
        }, "OK"

