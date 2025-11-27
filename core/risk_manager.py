"""
Risk Management - расчет стоп-лоссов, тейк-профитов и проверка защиты от скама.
"""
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
    def calculate_trade_plan(price, atr):
        """
        Расчет торгового плана на основе ATR.
        
        Args:
            price: Текущая цена входа
            atr: Average True Range
            
        Returns:
            dict: {'stop_loss': float, 'take_profit': float, 'risk_pct': float}
        """
        stop_loss = price - (atr * config.ATR_MULTIPLIER)
        take_profit = price + (atr * config.ATR_MULTIPLIER * 1.5) 
        risk_pct = ((price - stop_loss) / price) * 100
        return {
            'stop_loss': stop_loss,
            'take_profit': take_profit,
            'risk_pct': risk_pct
        }

