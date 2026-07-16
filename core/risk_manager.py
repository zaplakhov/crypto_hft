"""
Risk Management - расчет стоп-лоссов, тейк-профитов и проверка защиты от скама.
"""

from typing import Dict, List, Optional

import config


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
    def calculate_trade_plan(price, atr, atr_multiplier=None, plan_mode="atr", structural_levels=None, multi_tp=False):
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
        if plan_mode == "structural":
            use_structural = True
        elif plan_mode == "hybrid" and structural_levels:
            # В hybrid режиме используем структурный план если есть уровни
            use_structural = True

        if use_structural and structural_levels:
            plan = RiskManager.calculate_structural_plan(
                price,
                structural_levels,
                min_rr=getattr(config, "MIN_STRUCTURAL_RR", 1.5),
                atr=atr,
                atr_multiplier=atr_multiplier,
            )
        else:
            # Fallback на ATR план
            plan = RiskManager._calculate_atr_plan(price, atr, atr_multiplier)
            plan["plan_mode"] = "atr"

        # Если нужен многоступенчатый TP
        if multi_tp and getattr(config, "MULTI_TP_ENABLED", True):
            multi_plan = RiskManager.calculate_multi_tp_plan(price, atr, structural_levels, atr_multiplier)
            # Объединяем планы
            plan.update(multi_plan)

        return plan

    @staticmethod
    def _calculate_atr_plan(price, atr, atr_multiplier):
        """Расчет ATR плана (базовый метод)."""
        stop_loss = price - (atr * atr_multiplier)
        take_profit = price + (atr * atr_multiplier * 1.5)
        risk_pct = ((price - stop_loss) / price) * 100
        return {"stop_loss": stop_loss, "take_profit": take_profit, "risk_pct": risk_pct, "plan_mode": "atr"}

    @staticmethod
    def calculate_structural_plan(
        price: float,
        structural_levels: Dict,
        min_rr: float = 1.5,
        atr: Optional[float] = None,
        atr_multiplier: Optional[float] = None,
    ) -> Dict:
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
        swing_highs = structural_levels.get("swing_highs", [])
        swing_lows = structural_levels.get("swing_lows", [])
        high_volume_levels = structural_levels.get("high_volume_levels", [])
        recent_high = structural_levels.get("recent_high", price * 1.1)
        recent_low = structural_levels.get("recent_low", price * 0.9)

        # Есть ли хоть один реальный структурный уровень по нужную сторону от цены?
        has_support_level = (
            any(low < price for low in swing_lows)
            or any(level < price for level in high_volume_levels)
            or recent_low < price
        )
        has_resistance_level = (
            any(high > price for high in swing_highs)
            or any(level > price for level in high_volume_levels)
            or recent_high > price
        )

        # Если не нашли структурные уровни, используем ATR fallback
        if not has_support_level or not has_resistance_level:
            if atr and atr_multiplier:
                return RiskManager._calculate_atr_plan(price, atr, atr_multiplier)
            else:
                # Минимальный fallback
                support = price * 0.98
                resistance = price * 1.02
        else:
            # Найти ближайший уровень поддержки для SL
            support = RiskManager.find_nearest_support(price, swing_lows, high_volume_levels, recent_low)

            # Найти ближайший уровень сопротивления для TP
            resistance = RiskManager.find_nearest_resistance(price, swing_highs, high_volume_levels, recent_high)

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

        return {"stop_loss": support, "take_profit": resistance, "risk_pct": risk_pct, "plan_mode": "structural"}

    @staticmethod
    def find_nearest_support(
        price: float, swing_lows: List[float], volume_levels: List[float], recent_low: float
    ) -> float:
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
    def find_nearest_resistance(
        price: float, swing_highs: List[float], volume_levels: List[float], recent_high: float
    ) -> float:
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
    def calculate_multi_tp_plan(
        price: float, atr: float, structural_levels: Optional[Dict] = None, atr_multiplier: Optional[float] = None
    ) -> Dict:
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
            atr_multiplier = getattr(config, "ATR_MULTIPLIER", 2.5)

        tp1_multiplier = getattr(config, "TP1_ATR_MULTIPLIER", 1.5)
        tp2_multiplier = getattr(config, "TP2_ATR_MULTIPLIER", 2.5)
        tp1_size = getattr(config, "TP1_SIZE", 0.5)
        tp2_size = getattr(config, "TP2_SIZE", 0.5)
        sl_after_tp1_pct = getattr(config, "SL_AFTER_TP1_PCT", 0.3)

        # Базовые TP на основе ATR
        tp1 = price + (atr * tp1_multiplier)
        tp2 = price + (atr * tp2_multiplier)

        # Если есть структурные уровни, используем их для корректировки
        if structural_levels:
            swing_highs = structural_levels.get("swing_highs", [])
            high_volume_levels = structural_levels.get("high_volume_levels", [])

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

        return {"tp1": tp1, "tp2": tp2, "tp1_size": tp1_size, "tp2_size": tp2_size, "sl_after_tp1": sl_after_tp1}

    @staticmethod
    def calculate_mean_reversion_plan(
        price: float, ema: float, atr: float, side: str, atr_multiplier: float = 1.5
    ) -> Dict:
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
        if side == "buy":
            # Покупка: цена ниже EMA, ожидаем откат к EMA
            take_profit = ema
            stop_loss = price - (atr * atr_multiplier)
        else:  # sell
            # Продажа: цена выше EMA, ожидаем откат к EMA
            take_profit = ema
            stop_loss = price + (atr * atr_multiplier)

        risk = abs(price - stop_loss)
        risk_pct = (risk / price) * 100 if price > 0 else 0.0

        return {"stop_loss": stop_loss, "take_profit": take_profit, "risk_pct": risk_pct, "plan_mode": "mean_reversion"}

    @staticmethod
    def calculate_range_plan(price: float, support: float, resistance: float, atr: float, side: str) -> Dict:
        """
        Рассчитывает план для Range Trading с поддержкой TP1/TP2, безубытка и обеих сторон.
        SL ставится за границей, но не ближе max(ATR*mult, MIN_SL_PCT) от входа.
        R:R проверяется по TP1 (достижимая цель), а не по растянутому TP2.
        """
        range_width = resistance - support
        mid_range = (support + resistance) / 2

        sl_atr_mult = getattr(config, "RANGE_SL_ATR_MULT", 1.0)
        min_sl_pct = getattr(config, "RANGE_MIN_SL_PCT", 0.4)
        min_sl_dist = max(atr * sl_atr_mult, price * min_sl_pct / 100.0)

        if side == "buy":
            # SL за поддержкой, но не ближе гарантированного минимума
            structural_sl = support - atr * 0.5
            stop_loss = min(structural_sl, price - min_sl_dist)
            take_profit = resistance
        else:  # sell
            structural_sl = resistance + atr * 0.5
            stop_loss = max(structural_sl, price + min_sl_dist)
            take_profit = support

        risk = abs(price - stop_loss)
        if risk <= 0:
            risk = price * 0.02
            stop_loss = price - risk if side == "buy" else price + risk

        risk_pct = (risk / price) * 100 if price > 0 else 0.0

        plan = {
            "stop_loss": stop_loss,
            "take_profit": take_profit,
            "risk_pct": risk_pct,
            "plan_mode": "range",
            "side": side,
            "mid_range": mid_range,
            "range_width": range_width,
        }

        min_rr = getattr(config, "RANGE_MIN_RR", 1.5)

        if getattr(config, "RANGE_USE_PARTIAL_TP", True):
            tp1_size = getattr(config, "RANGE_TP1_SIZE", 0.5)
            tp2_dist = getattr(config, "RANGE_TP2_DIST", 0.95)

            # TP1 — частичная фиксация на середине диапазона (Mid-Range).
            # Инвариант: TP1 всегда достижим ВНУТРИ диапазона (в сторону профита,
            # не дальше границы-цели). Растягивать TP1 за границу под min_RR нельзя —
            # тогда частичная фиксация не срабатывает вовсе (цена бьёт границу раньше).
            # R:R под min_RR обеспечивает основной TP (граница), а не TP1.
            if side == "buy":
                tp2 = support + range_width * tp2_dist
                # tp1 = mid, но строго между entry и границей (take_profit = resistance)
                tp1 = min(max(mid_range, price), take_profit)
                # если вход уже около/за серединой — берём половину пути до границы
                if tp1 <= price:
                    tp1 = price + (take_profit - price) * 0.5
            else:  # sell
                tp2 = resistance - range_width * tp2_dist
                tp1 = max(min(mid_range, price), take_profit)
                if tp1 >= price:
                    tp1 = price - (price - take_profit) * 0.5

            fee_buffer = 0.001
            sl_after_tp1 = price * (1 + fee_buffer) if side == "buy" else price * (1 - fee_buffer)
            tp2_size = 1.0 - tp1_size

            plan.update(
                {
                    "tp1": tp1,
                    "tp2": tp2,
                    "tp1_size": tp1_size,
                    "tp2_size": tp2_size,
                    "sl_after_tp1": sl_after_tp1,
                }
            )
        else:
            # Без partial: TP растягиваем до min_rr по основному TP
            reward = abs(take_profit - price)
            if risk > 0 and reward / risk < min_rr:
                take_profit = price + risk * min_rr if side == "buy" else price - risk * min_rr
                plan["take_profit"] = take_profit

        return plan
