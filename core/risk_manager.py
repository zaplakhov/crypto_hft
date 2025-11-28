"""
Risk Management - расчет стоп-лоссов, тейк-профитов и проверка защиты от скама.
"""
import config
from typing import Dict, Optional, List


class RiskManager:
    """Управление рисками и расчет торговых планов."""
    
    @staticmethod
    def check_scam_protection(percentage, spread):
        """
        Проверка защиты от скама: pump и spread фильтры.
        
        Args:
            percentage: Изменение цены в процентах
            spread: Спред в процентах
            
        Returns:
            tuple: (is_safe: bool, reason: str)
        """
        if config.CHECK_PUMP and percentage > config.MAX_PUMP_PERCENT: 
            return False, f"Pumped (+{percentage}%)"
        if config.CHECK_SPREAD and spread > config.MAX_SPREAD_PERCENT: 
            return False, f"Spread ({spread:.2f}%)"
        return True, "OK"

    @staticmethod
    def calculate_trade_plan(price, atr, atr_multiplier=None, plan_mode='atr', 
                            structural_levels=None, multi_tp=False):
        """
        Расчет торгового плана на основе ATR или структурных уровней.
        
        Args:
            price: Текущая цена входа
            atr: Average True Range
            atr_multiplier: Множитель ATR (по умолчанию из config.ATR_MULTIPLIER)
            plan_mode: Режим плана ('atr', 'structural', 'hybrid')
            structural_levels: Структурные уровни (если plan_mode != 'atr')
            multi_tp: Использовать многоступенчатый TP (TP1/TP2)
            
        Returns:
            dict: {
                'stop_loss': float, 
                'take_profit': float (или 'tp1', 'tp2' если multi_tp),
                'risk_pct': float,
                'plan_mode': str,
                ... (дополнительные поля для multi_tp)
            }
        """
        if atr_multiplier is None:
            atr_multiplier = config.ATR_MULTIPLIER
        
        # Определяем режим плана
        use_structural = False
        if plan_mode == 'structural':
            use_structural = True
        elif plan_mode == 'hybrid' and structural_levels:
            # В hybrid режиме используем структурный план если есть уровни
            use_structural = True
        
        if use_structural and structural_levels:
            plan = RiskManager.calculate_structural_plan(
                price, structural_levels, 
                min_rr=getattr(config, 'MIN_STRUCTURAL_RR', 1.5),
                atr=atr, atr_multiplier=atr_multiplier
            )
        else:
            # Fallback на ATR план
            plan = RiskManager._calculate_atr_plan(price, atr, atr_multiplier)
            plan['plan_mode'] = 'atr'
        
        # Если нужен многоступенчатый TP
        if multi_tp and getattr(config, 'MULTI_TP_ENABLED', True):
            multi_plan = RiskManager.calculate_multi_tp_plan(
                price, atr, structural_levels, atr_multiplier
            )
            # Объединяем планы
            plan.update(multi_plan)
        
        return plan
    
    @staticmethod
    def _calculate_atr_plan(price, atr, atr_multiplier):
        """Расчет ATR плана (базовый метод)."""
        stop_loss = price - (atr * atr_multiplier)
        take_profit = price + (atr * atr_multiplier * 1.5) 
        risk_pct = ((price - stop_loss) / price) * 100
        return {
            'stop_loss': stop_loss,
            'take_profit': take_profit,
            'risk_pct': risk_pct,
            'plan_mode': 'atr'
        }
    
    @staticmethod
    def calculate_structural_plan(price: float, structural_levels: Dict, 
                                   min_rr: float = 1.5, atr: Optional[float] = None,
                                   atr_multiplier: Optional[float] = None) -> Dict:
        """
        Рассчитывает план на основе структурных уровней.
        
        Args:
            price: Текущая цена входа
            structural_levels: Структурные уровни из StructuralLevelsDetector
            min_rr: Минимальный R:R
            atr: ATR для fallback
            atr_multiplier: Множитель ATR для fallback
            
        Returns:
            dict: {'stop_loss': float, 'take_profit': float, 'risk_pct': float, 'plan_mode': 'structural'}
        """
        swing_highs = structural_levels.get('swing_highs', [])
        swing_lows = structural_levels.get('swing_lows', [])
        high_volume_levels = structural_levels.get('high_volume_levels', [])
        recent_high = structural_levels.get('recent_high', price * 1.1)
        recent_low = structural_levels.get('recent_low', price * 0.9)
        
        # Найти ближайший уровень поддержки для SL
        support = RiskManager.find_nearest_support(
            price, swing_lows, high_volume_levels, recent_low
        )
        
        # Найти ближайший уровень сопротивления для TP
        resistance = RiskManager.find_nearest_resistance(
            price, swing_highs, high_volume_levels, recent_high
        )
        
        # Если не нашли структурные уровни, используем ATR fallback
        if support >= price or resistance <= price:
            if atr and atr_multiplier:
                return RiskManager._calculate_atr_plan(price, atr, atr_multiplier)
            else:
                # Минимальный fallback
                support = price * 0.98
                resistance = price * 1.02
        
        # Проверка минимального R:R
        risk = price - support
        reward = resistance - price
        
        if risk <= 0:
            # Если SL выше цены, используем ATR fallback
            if atr and atr_multiplier:
                return RiskManager._calculate_atr_plan(price, atr, atr_multiplier)
            support = price * 0.98
        
        if reward <= 0:
            # Если TP ниже цены, используем ATR fallback
            if atr and atr_multiplier:
                return RiskManager._calculate_atr_plan(price, atr, atr_multiplier)
            resistance = price * 1.02
        
        # Пересчитываем risk/reward
        risk = price - support
        reward = resistance - price
        rr = reward / risk if risk > 0 else 0
        
        # Если R:R меньше минимума, корректируем TP
        if rr < min_rr:
            # Увеличиваем TP чтобы достичь min_rr
            resistance = price + (risk * min_rr)
        
        risk_pct = ((price - support) / price) * 100
        
        return {
            'stop_loss': support,
            'take_profit': resistance,
            'risk_pct': risk_pct,
            'plan_mode': 'structural'
        }
    
    @staticmethod
    def find_nearest_support(price: float, swing_lows: List[float], 
                            volume_levels: List[float], recent_low: float) -> float:
        """
        Находит ближайший уровень поддержки ниже цены.
        
        Args:
            price: Текущая цена
            swing_lows: Список swing lows
            volume_levels: Список уровней объема
            recent_low: Недавний минимум
            
        Returns:
            Ближайший уровень поддержки
        """
        candidates = []
        
        # Добавляем swing lows ниже цены
        for low in swing_lows:
            if low < price:
                candidates.append(low)
        
        # Добавляем уровни объема ниже цены
        for level in volume_levels:
            if level < price:
                candidates.append(level)
        
        # Добавляем recent low если ниже цены
        if recent_low < price:
            candidates.append(recent_low)
        
        if not candidates:
            # Fallback: используем 2% ниже цены
            return price * 0.98
        
        # Возвращаем ближайший к цене уровень (но ниже неё)
        candidates.sort(reverse=True)  # От большего к меньшему
        return candidates[0]  # Самый близкий к цене, но ниже
    
    @staticmethod
    def find_nearest_resistance(price: float, swing_highs: List[float], 
                               volume_levels: List[float], recent_high: float) -> float:
        """
        Находит ближайший уровень сопротивления выше цены.
        
        Args:
            price: Текущая цена
            swing_highs: Список swing highs
            volume_levels: Список уровней объема
            recent_high: Недавний максимум
            
        Returns:
            Ближайший уровень сопротивления
        """
        candidates = []
        
        # Добавляем swing highs выше цены
        for high in swing_highs:
            if high > price:
                candidates.append(high)
        
        # Добавляем уровни объема выше цены
        for level in volume_levels:
            if level > price:
                candidates.append(level)
        
        # Добавляем recent high если выше цены
        if recent_high > price:
            candidates.append(recent_high)
        
        if not candidates:
            # Fallback: используем 2% выше цены
            return price * 1.02
        
        # Возвращаем ближайший к цене уровень (но выше неё)
        candidates.sort()  # От меньшего к большему
        return candidates[0]  # Самый близкий к цене, но выше
    
    @staticmethod
    def calculate_multi_tp_plan(price: float, atr: float, 
                                structural_levels: Optional[Dict] = None,
                                atr_multiplier: Optional[float] = None) -> Dict:
        """
        Рассчитывает план с TP1 и TP2.
        
        Args:
            price: Текущая цена входа
            atr: Average True Range
            structural_levels: Структурные уровни (опционально)
            atr_multiplier: Множитель ATR
            
        Returns:
            dict: {
                'tp1': float,
                'tp2': float,
                'tp1_size': float,
                'tp2_size': float,
                'sl_after_tp1': float
            }
        """
        if atr_multiplier is None:
            atr_multiplier = getattr(config, 'ATR_MULTIPLIER', 2.5)
        
        tp1_multiplier = getattr(config, 'TP1_ATR_MULTIPLIER', 1.5)
        tp2_multiplier = getattr(config, 'TP2_ATR_MULTIPLIER', 2.5)
        tp1_size = getattr(config, 'TP1_SIZE', 0.5)
        tp2_size = getattr(config, 'TP2_SIZE', 0.5)
        sl_after_tp1_pct = getattr(config, 'SL_AFTER_TP1_PCT', 0.3)
        
        # Базовые TP на основе ATR
        tp1 = price + (atr * tp1_multiplier)
        tp2 = price + (atr * tp2_multiplier)
        
        # Если есть структурные уровни, используем их для корректировки
        if structural_levels:
            swing_highs = structural_levels.get('swing_highs', [])
            high_volume_levels = structural_levels.get('high_volume_levels', [])
            
            # Ищем ближайшие уровни выше цены для TP1 и TP2
            resistance_levels = []
            for high in swing_highs:
                if high > price:
                    resistance_levels.append(high)
            for level in high_volume_levels:
                if level > price:
                    resistance_levels.append(level)
            
            if resistance_levels:
                resistance_levels.sort()  # От меньшего к большему
                
                # TP1: ближайший разумный уровень
                if len(resistance_levels) >= 1:
                    tp1_candidate = resistance_levels[0]
                    # Используем структурный уровень если он не слишком далеко от ATR TP1
                    if abs(tp1_candidate - tp1) / price < 0.05:  # В пределах 5%
                        tp1 = tp1_candidate
                
                # TP2: следующий уровень или более дальний
                if len(resistance_levels) >= 2:
                    tp2_candidate = resistance_levels[1]
                    if abs(tp2_candidate - tp2) / price < 0.1:  # В пределах 10%
                        tp2 = tp2_candidate
                elif len(resistance_levels) >= 1:
                    # Если только один уровень, делаем TP2 дальше
                    tp2 = tp1 + (atr * tp1_multiplier)
        
        # SL после TP1: entry + небольшой зафиксированный плюс
        sl_after_tp1 = price * (1 + sl_after_tp1_pct / 100)
        
        return {
            'tp1': tp1,
            'tp2': tp2,
            'tp1_size': tp1_size,
            'tp2_size': tp2_size,
            'sl_after_tp1': sl_after_tp1
        }
    
    @staticmethod
    def calculate_mean_reversion_plan(price: float, ema: float, atr: float, 
                                     side: str, atr_multiplier: float = 1.5) -> Dict:
        """
        Рассчитывает план для Mean Reversion стратегии.
        
        Args:
            price: Текущая цена входа
            ema: Значение EMA (среднее значение)
            atr: Average True Range
            side: Направление сделки ('buy' или 'sell')
            atr_multiplier: Множитель ATR для SL
            
        Returns:
            dict: {
                'stop_loss': float,
                'take_profit': float,  # EMA (цель отката)
                'risk_pct': float,
                'plan_mode': 'mean_reversion'
            }
        """
        if side == 'buy':
            # Покупка: цена ниже EMA, ожидаем откат к EMA
            take_profit = ema
            stop_loss = price - (atr * atr_multiplier)
        else:  # sell
            # Продажа: цена выше EMA, ожидаем откат к EMA
            take_profit = ema
            stop_loss = price + (atr * atr_multiplier)
        
        risk = abs(price - stop_loss)
        risk_pct = (risk / price) * 100 if price > 0 else 0.0
        
        return {
            'stop_loss': stop_loss,
            'take_profit': take_profit,
            'risk_pct': risk_pct,
            'plan_mode': 'mean_reversion'
        }
    
    @staticmethod
    def calculate_range_plan(price: float, support: float, resistance: float, 
                             atr: float, side: str) -> Dict:
        """
        Рассчитывает план для Range Trading с поддержкой TP1/TP2 и безубытка.
        
        Args:
            price: Текущая цена входа
            support: Уровень поддержки
            resistance: Уровень сопротивления
            atr: Average True Range
            side: 'buy' или 'sell'
            
        Returns:
            dict: План с tp1, tp2, tp1_size, tp2_size, sl_after_tp1, stop_loss, take_profit
        """
        range_width = resistance - support
        mid_range = (support + resistance) / 2
        
        # Базовые SL и TP (для обратной совместимости)
        if side == 'buy':
            stop_loss = support - (atr * 0.5)  # Небольшой отступ от поддержки
            take_profit = resistance  # Полный TP на сопротивлении
        else:  # sell
            stop_loss = resistance + (atr * 0.5)  # Небольшой отступ от сопротивления
            take_profit = support  # Полный TP на поддержке
        
        # Проверка минимального R:R на основе базового плана
        risk = abs(price - stop_loss)
        reward = abs(take_profit - price)
        if risk <= 0:
            risk = price * 0.02  # Fallback: 2% риск
        
        min_rr = getattr(config, 'RANGE_MIN_RR', 1.5)
        if reward / risk < min_rr:
            # Корректируем TP для достижения минимального R:R
            if side == 'buy':
                take_profit = price + (risk * min_rr)
            else:
                take_profit = price - (risk * min_rr)
            reward = abs(take_profit - price)
        
        risk_pct = (risk / price) * 100 if price > 0 else 0.0
        
        plan = {
            'stop_loss': stop_loss,
            'take_profit': take_profit,
            'risk_pct': risk_pct,
            'plan_mode': 'range',
            'mid_range': mid_range,
            'range_width': range_width
        }
        
        # Если включена частичная фиксация, добавляем TP1/TP2
        if getattr(config, 'RANGE_USE_PARTIAL_TP', True):
            tp1_pct = getattr(config, 'RANGE_TP1_PCT', 0.5)
            tp1_size = getattr(config, 'RANGE_TP1_SIZE', 0.5)
            tp2_dist = getattr(config, 'RANGE_TP2_DIST', 0.95)
            
            # TP1 на середине диапазона (Mid-Range)
            tp1 = mid_range
            
            # TP2 с отступом от границы (95% ширины диапазона)
            if side == 'buy':
                # Для buy: TP2 не доходя до сопротивления
                tp2 = support + (range_width * tp2_dist)
            else:  # sell
                # Для sell: TP2 не доходя до поддержки
                tp2 = resistance - (range_width * tp2_dist)
            
            # SL после TP1 = безубыток (entry_price с учетом комиссии)
            # Комиссия обычно 0.1%, добавляем небольшой буфер
            fee_buffer = 0.001  # 0.1% буфер для комиссии
            if side == 'buy':
                sl_after_tp1 = price * (1 + fee_buffer)
            else:
                sl_after_tp1 = price * (1 - fee_buffer)
            
            # Размеры позиций для TP1 и TP2
            tp2_size = 1.0 - tp1_size  # Остаток после TP1
            
            plan.update({
                'tp1': tp1,
                'tp2': tp2,
                'tp1_size': tp1_size,
                'tp2_size': tp2_size,
                'sl_after_tp1': sl_after_tp1
            })
            
            # Проверка R:R на основе TP1 (более консервативный подход)
            risk_tp1 = abs(price - stop_loss)
            reward_tp1 = abs(tp1 - price)
            if risk_tp1 > 0 and reward_tp1 / risk_tp1 < min_rr:
                # Если TP1 не дает достаточный R:R, корректируем его
                if side == 'buy':
                    tp1 = price + (risk_tp1 * min_rr)
                else:
                    tp1 = price - (risk_tp1 * min_rr)
                plan['tp1'] = tp1
        
        return plan

