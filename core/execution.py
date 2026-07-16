"""
Execution Engine - исполнение сделок через ccxt с поддержкой paper trading и очереди сигналов.
"""

import asyncio
import time

from colorama import Fore, Style

import config
from core.logger import print
from strategies.entry_optimizer import EntryOptimizer


class ExecutionQueue:
    """Очередь для асинхронного исполнения сигналов от стратегии."""

    def __init__(self, executor):
        self.queue = asyncio.Queue()
        self.executor = executor
        self.running = False

    async def put_signal(self, symbol, plan, current_price, strategy=None):
        """Поместить сигнал в очередь для исполнения."""
        await self.queue.put({"symbol": symbol, "plan": plan, "current_price": current_price, "strategy": strategy})

    async def worker(self):
        """Worker для обработки сигналов из очереди."""
        self.running = True
        while self.running:
            try:
                signal = await asyncio.wait_for(self.queue.get(), timeout=1.0)
                symbol = signal["symbol"]
                plan = signal["plan"]
                current_price = signal["current_price"]
                strategy = signal.get("strategy")

                # Исполнение через executor (может быть блокирующим, но в отдельном worker)
                success = await self.executor.execute_trade(symbol, plan, current_price, strategy=strategy)
                if not success and config.CONSOLE_LOG:
                    print(f"{Fore.YELLOW}⚠️ Не удалось исполнить сигнал для {symbol}{Style.RESET_ALL}")

                self.queue.task_done()
            except asyncio.TimeoutError:
                continue
            except Exception as e:
                if config.CONSOLE_LOG:
                    print(f"{Fore.RED}⚠️ Ошибка в execution worker: {e}{Style.RESET_ALL}")

    def stop(self):
        """Остановить worker."""
        self.running = False


class ExecutionEngine:
    """Движок исполнения сделок с поддержкой paper trading."""

    def __init__(self, exchange, notifier, storage):
        self.exchange = exchange
        self.notifier = notifier
        self.storage = storage
        self.paper_positions = {}
        self._pos_seq = 0
        self.chart_base = "https://www.bybit.com/trade/usdt/"
        self.paper_balance = config.PAPER_START_BALANCE
        self.locked_margin = 0.0  # сколько забронировано под открытые бумажные позиции
        self.execution_queue = ExecutionQueue(self)
        self.entry_optimizer = EntryOptimizer(exchange) if getattr(config, "PULLBACK_ENTRY_ENABLED", True) else None

    def build_chart_link(self, symbol):
        # Bybit ждёт тикер деривативов в UPPERCASE (например VANAUSDT).
        # При lowercase биржа не находит инструмент и редиректит на дефолтный BTCUSDT.
        base = symbol.split("/")[0].replace(".", "")
        return f"{self.chart_base}{base.upper()}USDT"

    def _calc_equity(self):
        return self.paper_balance + self.locked_margin

    @staticmethod
    def _is_sl_hit(pos, price):
        if pos.get("side") == "sell":
            return price >= pos["sl"]
        return price <= pos["sl"]

    @staticmethod
    def _is_tp_hit(pos, price, tp):
        if tp is None:
            return False
        if pos.get("side") == "sell":
            return price <= tp
        return price >= tp

    def _realize_partial(self, pos, current_price, fraction):
        if fraction <= 0 or fraction >= 1:
            return 0.0
        stake = pos.get("stake", 0)
        qty = pos.get("qty", 0)
        if stake <= 0 or qty <= 0:
            return 0.0
        partial_stake = stake * fraction
        partial_qty = qty * fraction
        # направленный выход: шорт закрывается покупкой (цена хуже вверх), лонг - продажей (цена хуже вниз)
        if pos.get("side") == "sell":
            exit_fill = current_price * (1 + config.SLIPPAGE_PCT / 100)
        else:
            exit_fill = current_price * (1 - config.SLIPPAGE_PCT / 100)
        fee_rate = getattr(config, "TRADING_FEE_RATE", getattr(config, "TAKER_FEE_RATE", 0.0))
        entry_fill = pos.get("fill_entry", pos.get("entry"))
        if pos.get("side") == "sell":
            gross = (entry_fill - exit_fill) * partial_qty
        else:
            gross = (exit_fill - entry_fill) * partial_qty
        fee_open = partial_stake * fee_rate
        fee_close = (partial_qty * exit_fill) * fee_rate
        pnl_amount = gross - fee_open - fee_close

        # обновить балансы и позицию
        self.locked_margin = max(0.0, self.locked_margin - partial_stake)
        self.paper_balance += partial_stake + pnl_amount
        # накапливаем реализованный PnL, чтобы он вошёл в итоговый результат сделки
        pos["realized_pnl"] = pos.get("realized_pnl", 0.0) + pnl_amount
        pos["stake"] = stake - partial_stake
        pos["qty"] = qty - partial_qty
        # риск на остаток (не ниже 0), направленный
        if pos.get("entry"):
            if pos.get("side") == "sell":
                risk_fraction = max(0.0, (pos["sl"] - pos["entry"]) / pos["entry"])
            else:
                risk_fraction = max(0.0, (pos["entry"] - pos["sl"]) / pos["entry"])
        else:
            risk_fraction = 0.0
        pos["risk_amount"] = pos["stake"] * risk_fraction
        return pnl_amount

    async def execute_trade(self, symbol, plan, current_price, strategy=None):
        """Исполнить сделку (paper или real)."""
        # Проверка игнор-листа (дополнительная защита)
        ignore_list = getattr(config, "IGNORE_LIST", [])
        if symbol in ignore_list:
            if config.CONSOLE_LOG:
                print(f"{Fore.YELLOW}⚠️ Символ {symbol} в игнор-листе, сделка не открывается{Style.RESET_ALL}")
            return False

        # бумага
        if config.PAPER_TRADING:
            if len(self.paper_positions) >= config.MAX_OPEN_POSITIONS:
                if config.CONSOLE_LOG:
                    print(f"{Fore.YELLOW}⚠️ Max Paper positions reached{Style.RESET_ALL}")
                return False
            equity = self._calc_equity()
            free_cash = self.paper_balance
            if equity <= 0 or free_cash <= 0:
                if config.CONSOLE_LOG:
                    print(f"{Fore.YELLOW}⚠️ Баланс исчерпан{Style.RESET_ALL}")
                return False

            # Оптимизация точки входа через pullback (если включено)
            entry_price = current_price
            entry_quality = 1.0
            ideal_price = current_price

            # Получить zscore из plan (если есть)
            zscore = plan.get("zscore")
            extreme_zscore_threshold = getattr(config, "EXTREME_ZSCORE_THRESHOLD", 5.0)
            pullback_bypass_enabled = getattr(config, "PULLBACK_BYPASS_ENABLED", True)

            # Bypass pullback для экстремальных сигналов
            bypass_pullback = False
            if pullback_bypass_enabled and zscore and zscore >= extreme_zscore_threshold:
                bypass_pullback = True
                if config.CONSOLE_LOG:
                    print(
                        f"{Fore.CYAN}⚡ Bypass pullback: экстремальный Z-Score {zscore:.2f} >= {extreme_zscore_threshold}{Style.RESET_ALL}"
                    )

            # Bypass pullback для range-стратегии: вход должен быть у границы диапазона,
            # оптимизатор отката сместил бы entry и рассинхронизировал SL/TP плана
            if plan.get("plan_mode") == "range":
                bypass_pullback = True
                if config.CONSOLE_LOG:
                    print(f"{Fore.CYAN}⚡ Bypass pullback: range-вход у границы{Style.RESET_ALL}")

            if self.entry_optimizer and getattr(config, "PULLBACK_ENTRY_ENABLED", True) and not bypass_pullback:
                try:
                    ideal_price = current_price
                    optimized_price = await self.entry_optimizer.wait_for_pullback_entry(
                        symbol=symbol,
                        ideal_price=ideal_price,
                        current_price=current_price,
                        timeout_seconds=getattr(config, "PULLBACK_TIMEOUT_SECONDS", 60),
                        timeframe=getattr(config, "PULLBACK_TIMEFRAME", "1m"),
                        ema_period=getattr(config, "PULLBACK_EMA_PERIOD", 20),
                    )

                    if optimized_price:
                        entry_price = optimized_price
                        entry_quality = self.entry_optimizer.calculate_entry_quality(ideal_price, entry_price)
                except Exception as e:
                    if config.CONSOLE_LOG:
                        print(f"{Fore.YELLOW}⚠️ Ошибка оптимизации входа: {e}{Style.RESET_ALL}")
                    # Продолжаем с текущей ценой

            side = plan.get("side", "buy")
            if side == "sell":
                risk_fraction = (plan["stop_loss"] - entry_price) / entry_price
            else:
                risk_fraction = (entry_price - plan["stop_loss"]) / entry_price
            if risk_fraction <= 0:
                if config.CONSOLE_LOG:
                    print(f"{Fore.YELLOW}⚠️ Невалидный SL для {side}{Style.RESET_ALL}")
                return False
            target_risk_value = equity * config.RISK_PER_TRADE_PCT
            position_cap = equity * config.POSITION_SIZE_PCT
            stake_by_risk = target_risk_value / risk_fraction
            stake = min(position_cap, stake_by_risk, free_cash)

            # Динамический пересчет stake на основе качества входа
            if getattr(config, "ENTRY_QUALITY_STAKE_REDUCTION", True):
                entry_quality_threshold = getattr(config, "ENTRY_QUALITY_THRESHOLD", 0.7)
                if entry_quality < entry_quality_threshold:
                    # Уменьшаем stake пропорционально качеству
                    stake = stake * entry_quality
                    if config.CONSOLE_LOG:
                        print(f"{Fore.CYAN}ℹ️ Снижен stake из-за качества входа: {entry_quality:.2f}{Style.RESET_ALL}")

            if stake <= 0:
                if config.CONSOLE_LOG:
                    print(f"{Fore.YELLOW}⚠️ Ставка получилась нулевой{Style.RESET_ALL}")
                return False

            # лимит суммарного риска
            total_risk_open = sum(p.get("risk_amount", 0) for p in self.paper_positions.values())
            risk_amount_new = stake * risk_fraction
            if (total_risk_open + risk_amount_new) > (equity * config.MAX_TOTAL_RISK_PCT):
                if config.CONSOLE_LOG:
                    print(f"{Fore.YELLOW}⚠️ Превышен лимит общего риска{Style.RESET_ALL}")
                return False

            # списываем баланс и блокируем под позицию, как при реальной покупке/марже
            self.paper_balance -= stake
            self.locked_margin += stake
            # симулируем проскальзывание и фактическую цену входа (направленно: шорт продаётся хуже вниз, лонг покупается хуже вверх)
            if side == "sell":
                fill_entry = entry_price * (1 - config.SLIPPAGE_PCT / 100)
            else:
                fill_entry = entry_price * (1 + config.SLIPPAGE_PCT / 100)
            qty = stake / fill_entry
            # Поддержка многоступенчатого TP
            tp1 = plan.get("tp1")
            tp2 = plan.get("tp2")
            tp1_size = plan.get("tp1_size", 0.5)
            tp2_size = plan.get("tp2_size", 0.5)
            sl_after_tp1 = plan.get("sl_after_tp1")

            # Если нет TP1/TP2, используем обычный TP
            if not tp1:
                tp1 = plan.get("take_profit")

            self._pos_seq += 1
            base = symbol.split("/")[0]
            position_id = f"{base}-{self._pos_seq}"

            self.paper_positions[position_id] = {
                "entry": fill_entry,
                "side": side,
                "tp": plan.get("take_profit"),  # Основной TP (для обратной совместимости)
                "tp1": tp1,
                "tp2": tp2,
                "tp1_size": tp1_size,
                "tp2_size": tp2_size,
                "tp1_taken": False,
                "tp2_taken": False,
                "sl_after_tp1": sl_after_tp1,
                "sl": plan["stop_loss"],
                "start_time": time.time(),
                "symbol": symbol,
                "position_id": position_id,
                "peak": entry_price,  # для трейлинга (по рыночной цене)
                "stake": stake,
                "initial_stake": stake,  # исходный размер для расчёта итогового PnL% по всей сделке
                "realized_pnl": 0.0,  # накопленный PnL от частичных фиксаций (TP1/TP2)
                "risk_amount": risk_amount_new,
                "fill_entry": fill_entry,
                "qty": qty,
                "entry_quality": entry_quality,
                "plan_mode": plan.get("plan_mode", "atr"),
                "strategy": strategy,  # Сохраняем стратегию в позиции
            }

            if config.CONSOLE_LOG:
                print(
                    f"{Fore.MAGENTA}📝 Бумажная покупка: {symbol} @ {entry_price} (stake ${stake:.2f}, quality {entry_quality:.2f}){Style.RESET_ALL}"
                )

            self.storage.log_trade_open(
                symbol=symbol,
                side=side,
                entry=entry_price,
                sl=plan["stop_loss"],
                tp=plan.get("take_profit"),
                tp1=plan.get("tp1"),
                tp2=plan.get("tp2"),
                sl_after_tp1=plan.get("sl_after_tp1"),
                entry_quality=entry_quality,
                plan_mode=plan.get("plan_mode", "atr"),
                mode="paper",
                reason="signal_accepted",
                strategy=strategy,
                position_id=position_id,
            )

            pair_label = symbol.split(":")[0]
            chart_link = self.build_chart_link(symbol)

            # Расчеты риска и потенциала
            risk_pct = plan.get("risk_pct", ((fill_entry - plan["stop_loss"]) / fill_entry * 100))
            risk_amount = stake * (risk_pct / 100)
            if side == "sell":
                reward_pct = (fill_entry - plan["take_profit"]) / fill_entry * 100
            else:
                reward_pct = (plan["take_profit"] - fill_entry) / fill_entry * 100
            reward_amount = stake * (reward_pct / 100)
            risk_reward_ratio = reward_pct / risk_pct if risk_pct > 0 else 0

            # Форматирование времени
            from datetime import datetime

            time_str = datetime.now().strftime("%H:%M:%S")

            msg = (
                f"<b>✅ Открыта позиция: {pair_label}</b>\n"
                f"━━━━━━━━━━━━━━━━━━\n"
                f"💰 <b>Размер:</b> ${stake:.2f}\n"
                f"📊 <b>Количество:</b> {qty:.6f} {pair_label.split('/')[0]}\n"
                f"\n"
                f"<b>💹 Цены</b>\n"
                f"🎯 Entry: <code>{fill_entry:.6f}</code>\n"
                f"🛡 SL: <code>{plan['stop_loss']:.6f}</code>\n"
                f"🏁 TP: <code>{plan['take_profit']:.6f}</code>\n"
                f"\n"
                f"<b>📈 Риск/Награда</b>\n"
                f"⚠️ Риск: <b>{risk_pct:.2f}%</b> (${risk_amount:.2f})\n"
                f"🎁 Награда: <b>{reward_pct:.2f}%</b> (${reward_amount:.2f})\n"
                f"⚖️ R:R: <b>1:{risk_reward_ratio:.2f}</b>\n"
                f"\n"
                f"⏰ <b>Время:</b> {time_str}\n"
                f"📊 <b>Режим:</b> Paper Trading"
            )

            # Inline кнопки
            inline_keyboard = [
                [{"text": "📈 График", "url": chart_link}, {"text": "📂 Позиции", "callback_data": "show_positions"}]
            ]

            await self.notifier.send_alert(msg, inline_keyboard=inline_keyboard)
            return True
        else:
            # реал: проверяем баланс USDT
            try:
                # ccxt.async_support уже асинхронный
                bal = await self.exchange.fetch_balance()
                free_usdt = bal.get("USDT", {}).get("free", 0)
                if free_usdt < config.DEPOSIT_PER_TRADE:
                    if config.CONSOLE_LOG:
                        print(f"{Fore.YELLOW}⚠️ Недостаточно USDT для сделки (free {free_usdt}){Style.RESET_ALL}")
                    return False
            except Exception as e:
                if config.CONSOLE_LOG:
                    print(f"{Fore.YELLOW}⚠️ Не удалось получить баланс: {e}{Style.RESET_ALL}")
                return False
            # Реальная торговля пока не реализована
            if config.CONSOLE_LOG:
                print(f"{Fore.YELLOW}⚠️ Реальная торговля не активна в коде (stub){Style.RESET_ALL}")
            return False

    async def _finalize_position(self, position_id, current_price, result, reason_tag):
        pos = self.paper_positions.get(position_id)
        if not pos:
            return
        symbol = pos["symbol"]

        stake = pos.get("stake", 0)
        fill_entry = pos.get("fill_entry", pos["entry"])
        qty = pos.get("qty", stake / fill_entry if fill_entry else 0)
        # направленный выход: шорт закрывается покупкой, лонг - продажей
        if pos.get("side") == "sell":
            exit_fill = current_price * (1 + config.SLIPPAGE_PCT / 100)
            gross = (fill_entry - exit_fill) * qty
        else:
            exit_fill = current_price * (1 - config.SLIPPAGE_PCT / 100)
            gross = (exit_fill - fill_entry) * qty
        fee_rate = getattr(config, "TRADING_FEE_RATE", getattr(config, "TAKER_FEE_RATE", 0.0))
        fee_open = stake * fee_rate
        fee_close = (qty * exit_fill) * fee_rate
        # PnL остатка позиции + уже реализованный на TP1/TP2 (иначе прибыль частичных фиксаций теряется)
        realized_pnl = pos.get("realized_pnl", 0.0)
        pnl_amount = gross - fee_open - fee_close + realized_pnl
        # процент считаем от исходного размера позиции — по всей сделке, а не по остатку
        pnl_basis = pos.get("initial_stake", stake)
        pnl_percent = (pnl_amount / pnl_basis * 100) if pnl_basis else 0.0
        # Выход остатка по SL/трейлингу может быть плюсовым за счёт уже взятого TP1.
        # Классификация win/loss в статистике идёт по эмодзи в result (✅/❌),
        # поэтому приводим метку к фактическому знаку полного PnL — иначе winrate врёт.
        if reason_tag == "sl":
            if pnl_amount > 0:
                result = "✅ WIN (SL trail)" if pos.get("tp1_trailing") else "✅ WIN (SL)"
            else:
                result = "❌ LOSS (SL)"
        # вернуть залог (освободить) + вернуть его в баланс, учесть PnL отдельно
        self.locked_margin = max(0.0, self.locked_margin - stake)
        self.paper_balance += stake + pnl_amount
        duration = int(time.time() - pos["start_time"])

        if config.CONSOLE_LOG:
            color = Fore.GREEN if "WIN" in result else Fore.RED
            print(
                f"\n{color}{result} {symbol}: {pnl_percent:.2f}% ({duration}s) | Баланс: {self.paper_balance:.2f}{Style.RESET_ALL}"
            )

        pair_label = symbol.split(":")[0]
        entry_price = pos.get("entry", fill_entry)

        # Форматирование результата
        result_emoji = "✅" if "WIN" in result else "❌" if "LOSS" in result else "⚠️"
        pnl_emoji = "🟢" if pnl_percent >= 0 else "🔴"
        pnl_sign = "+" if pnl_percent >= 0 else ""

        # Форматирование длительности
        if duration < 60:
            duration_str = f"{duration}с"
        elif duration < 3600:
            duration_str = f"{int(duration // 60)}м {int(duration % 60)}с"
        else:
            hours = int(duration // 3600)
            minutes = int((duration % 3600) // 60)
            duration_str = f"{hours}ч {minutes}м"

        # Расчет комиссий
        fee_total = fee_open + fee_close

        # Направленная разница цены: для шорта прибыльно падение цены, поэтому знак считаем от стороны позиции
        if pos.get("side") == "sell":
            price_diff_pct = (entry_price - current_price) / entry_price * 100
        else:
            price_diff_pct = (current_price - entry_price) / entry_price * 100
        price_diff_sign = "+" if price_diff_pct >= 0 else ""

        # Форматирование времени
        from datetime import datetime

        time_str = datetime.now().strftime("%H:%M:%S")

        msg = (
            f"<b>{result_emoji} Позиция закрыта: {pair_label}</b>\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"{pnl_emoji} <b>PnL: {pnl_sign}{pnl_percent:.2f}%</b> ({pnl_sign}${pnl_amount:.2f})\n"
            f"\n"
            f"<b>💹 Цены</b>\n"
            f"🎯 Entry: <code>{entry_price:.6f}</code>\n"
            f"🚪 Exit: <code>{current_price:.6f}</code>\n"
            f"📊 Разница: <b>{price_diff_sign}{price_diff_pct:.2f}%</b>\n"
            f"\n"
            f"<b>💰 Финансы</b>\n"
            f"💵 Размер: ${stake:.2f}\n"
            f"💸 Комиссии: ${fee_total:.4f}\n"
            f"💰 Баланс: <b>${self.paper_balance:.2f}</b>\n"
            f"\n"
            f"⏱ <b>Длительность:</b> {duration_str}\n"
            f"⏰ <b>Время:</b> {time_str}\n"
            f"📝 <b>Причина:</b> {reason_tag}"
        )

        # Inline кнопка для просмотра статистики
        inline_keyboard = [[{"text": "📈 Статистика", "callback_data": "show_stats"}]]

        await self.notifier.send_alert(msg, inline_keyboard=inline_keyboard)

        # Определяем детали выхода
        tp1_taken = pos.get("tp1_taken", False)
        tp2_taken = pos.get("tp2_taken", False)
        exit_reason_detail = reason_tag
        if tp1_taken:
            exit_reason_detail += " (TP1 taken)"
        if tp2_taken:
            exit_reason_detail += " (TP2 taken)"

        self.storage.log_trade_close(
            symbol=symbol,
            entry=pos["entry"],
            exit_price=current_price,
            pnl_pct=pnl_percent,
            result=result,
            duration_sec=duration,
            mode="paper",
            reason=reason_tag,
            tp1_taken=tp1_taken,
            tp2_taken=tp2_taken,
            exit_reason_detail=exit_reason_detail,
            strategy=pos.get("strategy"),  # Получаем стратегию из позиции
            position_id=position_id,
        )

        del self.paper_positions[position_id]

    async def monitor_paper_positions(self, tickers):
        """Мониторинг открытых paper позиций."""
        if not self.paper_positions:
            return

        for position_id in list(self.paper_positions.keys()):
            pos = self.paper_positions[position_id]
            symbol = pos["symbol"]
            if symbol not in tickers:
                continue
            current_price = tickers[symbol]["last"]
            entry_price = pos.get("entry", current_price)
            pnl_pct_live = ((current_price - entry_price) / entry_price) * 100 if entry_price else 0.0
            now = time.time()

            side = pos.get("side", "buy")
            if side == "sell":
                pnl_pct_live = ((entry_price - current_price) / entry_price) * 100 if entry_price else 0.0

            # трейлинг: обновляем пик и подтягиваем SL в сторону прибыли, если достигнут порог профита
            if config.TRAIL_AFTER_PCT > 0:
                if side == "sell":
                    pos["peak"] = min(pos.get("peak", pos["entry"]), current_price)
                    peak_profit = ((pos["entry"] - pos["peak"]) / pos["entry"]) * 100
                    if peak_profit >= config.TRAIL_AFTER_PCT:
                        trail_stop = pos["peak"] * (1 + config.TRAIL_OFFSET_PCT / 100)
                        if trail_stop < pos["sl"]:
                            pos["sl"] = trail_stop
                else:
                    pos["peak"] = max(pos.get("peak", pos["entry"]), current_price)
                    peak_profit = ((pos["peak"] - pos["entry"]) / pos["entry"]) * 100
                    if peak_profit >= config.TRAIL_AFTER_PCT:
                        trail_stop = pos["peak"] * (1 - config.TRAIL_OFFSET_PCT / 100)
                        if trail_stop > pos["sl"]:
                            pos["sl"] = trail_stop

            # трейлинг остатка после TP1 (range): следуем за ценой в масштабе диапазона,
            # SL двигается только вверх (buy) / вниз (sell), не откатываясь назад
            if pos.get("tp1_trailing") and getattr(config, "RANGE_TP1_TRAIL_ENABLED", True):
                trail_after = getattr(config, "RANGE_TP1_TRAIL_AFTER_PCT", 0.3)
                trail_offset = getattr(config, "RANGE_TP1_TRAIL_OFFSET_PCT", 0.15)
                if side == "sell":
                    pos["peak"] = min(pos.get("peak", pos["entry"]), current_price)
                    peak_profit = ((pos["entry"] - pos["peak"]) / pos["entry"]) * 100
                    if peak_profit >= trail_after:
                        trail_stop = pos["peak"] * (1 + trail_offset / 100)
                        if trail_stop < pos["sl"]:
                            pos["sl"] = trail_stop
                else:
                    pos["peak"] = max(pos.get("peak", pos["entry"]), current_price)
                    peak_profit = ((pos["peak"] - pos["entry"]) / pos["entry"]) * 100
                    if peak_profit >= trail_after:
                        trail_stop = pos["peak"] * (1 - trail_offset / 100)
                        if trail_stop > pos["sl"]:
                            pos["sl"] = trail_stop

            # безубыток
            if config.BREAKEVEN_AFTER_PCT > 0 and pnl_pct_live >= config.BREAKEVEN_AFTER_PCT:
                if side == "sell" and pos["sl"] > pos["entry"]:
                    pos["sl"] = pos["entry"]
                elif side == "buy" and pos["sl"] < pos["entry"]:
                    pos["sl"] = pos["entry"]

            # Многоступенчатый выход: проверка TP1
            tp1 = pos.get("tp1")
            tp2 = pos.get("tp2")
            tp1_taken = pos.get("tp1_taken", False)
            tp2_taken = pos.get("tp2_taken", False)

            # Проверка TP1
            if tp1 and not tp1_taken and self._is_tp_hit(pos, current_price, tp1):
                tp1_size = pos.get("tp1_size", 0.5)
                pnl_realized = self._realize_partial(pos, current_price, tp1_size)
                pos["tp1_taken"] = True

                # Поднимаем SL после TP1 (безубыток)
                sl_after_tp1 = pos.get("sl_after_tp1")
                plan_mode = pos.get("plan_mode", "atr")
                strategy = pos.get("strategy", "")

                # Для Range Trading: если sl_after_tp1 не установлен, используем entry_price
                if plan_mode == "range" or strategy == "range":
                    if sl_after_tp1:
                        pos["sl"] = sl_after_tp1
                    else:
                        # Fallback: устанавливаем безубыток на entry_price
                        pos["sl"] = entry_price

                    # Включаем трейлинг остатка: sl_after_tp1 — только стартовый якорь
                    # (безубыток/лёгкий плюс), дальше SL следует за ценой и фиксирует
                    # часть хода на откате вместо жёсткого выхода в ноль.
                    if getattr(config, "RANGE_TP1_TRAIL_ENABLED", True):
                        pos["tp1_trailing"] = True
                        # пик считаем от текущей цены на момент TP1
                        pos["peak"] = current_price

                    # Пересчитываем risk_amount для оставшейся позиции
                    remaining_stake = pos.get("stake", 0)
                    if entry_price > 0:
                        risk_fraction = max(0.0, abs(entry_price - pos["sl"]) / entry_price)
                        pos["risk_amount"] = remaining_stake * risk_fraction
                else:
                    # Для других стратегий используем существующую логику
                    if sl_after_tp1:
                        pos["sl"] = sl_after_tp1
                        remaining_stake = pos.get("stake", 0)
                        if entry_price > 0:
                            risk_fraction = max(0.0, abs(entry_price - pos["sl"]) / entry_price)
                            pos["risk_amount"] = remaining_stake * risk_fraction

                if config.CONSOLE_LOG:
                    print(
                        f"{Fore.CYAN}ℹ️ TP1 взят {symbol}: +${pnl_realized:.2f}, остаток ${pos.get('stake', 0):.2f}, SL → {pos['sl']:.6f}{Style.RESET_ALL}"
                    )

            # Проверка TP2
            if tp2 and not tp2_taken and self._is_tp_hit(pos, current_price, tp2):
                tp2_size = pos.get("tp2_size", 0.5)
                pnl_realized = self._realize_partial(pos, current_price, tp2_size)
                pos["tp2_taken"] = True

                if config.CONSOLE_LOG:
                    print(
                        f"{Fore.CYAN}ℹ️ TP2 взят {symbol}: +${pnl_realized:.2f}, остаток ${pos.get('stake', 0):.2f}{Style.RESET_ALL}"
                    )

            # Старая логика частичной фиксации (для обратной совместимости)
            if (
                config.PARTIAL_TP_PCT > 0
                and (not tp1)
                and (not pos.get("tp1_taken"))
                and pnl_pct_live >= config.PARTIAL_TP_PCT
            ):
                pnl_realized = self._realize_partial(pos, current_price, config.PARTIAL_TP_SIZE)
                pos["tp1_taken"] = True
                if config.CONSOLE_LOG:
                    print(
                        f"{Fore.CYAN}ℹ️ Частичный выход {symbol}: +${pnl_realized:.2f}, остаток ${pos.get('stake', 0):.2f}{Style.RESET_ALL}"
                    )

            # Определяем текущий SL (может быть обновлен после TP1)
            current_sl = pos.get("sl", pos.get("stop_loss", 0))

            # Проверка основного TP (если TP1/TP2 не используются или уже взяты)
            main_tp = pos.get("tp")
            if main_tp and self._is_tp_hit(pos, current_price, main_tp):
                # Если есть остаток позиции после TP1/TP2, закрываем его
                if pos.get("stake", 0) > 0:
                    await self._finalize_position(position_id, main_tp, "✅ WIN (TP)", "tp")
                else:
                    # Позиция уже полностью закрыта через TP1/TP2
                    pass
            elif self._is_sl_hit(pos, current_price):
                await self._finalize_position(position_id, current_sl, "❌ LOSS (SL)", "sl")
            else:
                # Time-based exit
                plan_mode = pos.get("plan_mode", "atr")
                strategy = pos.get("strategy", "")

                # Для Range Trading: используем специфичный таймаут
                if (plan_mode == "range" or strategy == "range") and getattr(config, "RANGE_MAX_HOLD_TIME", 0) > 0:
                    range_timeout = getattr(config, "RANGE_MAX_HOLD_TIME", 30) * 60  # Конвертируем в секунды
                    elapsed_time = now - pos["start_time"]

                    if elapsed_time >= range_timeout:
                        # Проверяем, что PnL близок к нулю (не более 0.5% в любую сторону)
                        if abs(pnl_pct_live) < 0.5:
                            await self._finalize_position(
                                position_id, current_price, "⚠️ STALE RANGE TRADE", "range_timeout"
                            )
                        # Если есть прибыль/убыток, используем общий таймаут
                        elif config.TIMEOUT_MINUTES > 0:
                            ttl = config.TIMEOUT_MINUTES * 60
                            if elapsed_time >= ttl:
                                await self._finalize_position(position_id, current_price, "⚠️ TIMEOUT CLOSE", "timeout")
                # Общий тайм-аут для других стратегий
                elif config.TIMEOUT_MINUTES > 0:
                    ttl = config.TIMEOUT_MINUTES * 60
                    if (now - pos["start_time"]) >= ttl:
                        await self._finalize_position(position_id, current_price, "⚠️ TIMEOUT CLOSE", "timeout")

    async def force_close_all(self, tickers, reason="manual_close_all"):
        """Принудительно закрыть все позиции."""
        for position_id in list(self.paper_positions.keys()):
            pos = self.paper_positions.get(position_id)
            if not pos:
                continue
            price = tickers.get(pos["symbol"], {}).get("last")
            if price:
                await self._finalize_position(position_id, price, "⚠️ CLOSED MANUAL", reason)

    async def force_close_symbol(self, symbol, tickers, reason="manual_close"):
        """Принудительно закрыть ВСЕ позиции по символу."""
        closed_any = False
        for position_id in list(self.paper_positions.keys()):
            pos = self.paper_positions.get(position_id)
            if not pos or pos["symbol"] != symbol:
                continue
            price = tickers.get(symbol, {}).get("last")
            if not price:
                continue
            await self._finalize_position(position_id, price, "⚠️ CLOSED MANUAL", reason)
            closed_any = True
        return closed_any

    async def force_close_position(self, position_id, tickers, reason="manual_close"):
        """Принудительно закрыть одну позицию по её position_id."""
        pos = self.paper_positions.get(position_id)
        if not pos:
            return False
        price = tickers.get(pos["symbol"], {}).get("last")
        if not price:
            return False
        await self._finalize_position(position_id, price, "⚠️ CLOSED MANUAL", reason)
        return True
