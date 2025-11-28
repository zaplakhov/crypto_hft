"""
Telegram Bot Service - уведомления и управление через Telegram.
"""
import asyncio
import aiohttp
import config
import time
from datetime import datetime, timedelta
from colorama import Fore, Style
from core.logger import print


class TelegramNotifier:
    """Отправка уведомлений в Telegram."""
    
    def __init__(self):
        self.token = config.TG_BOT_TOKEN
        self.chat_id = config.TG_CHAT_ID
        self.base_url = f"https://api.telegram.org/bot{self.token}"

    async def send_alert(self, message, inline_keyboard=None):
        """Отправить алерт в Telegram."""
        if not self.token: 
            return
        payload = {
            'chat_id': self.chat_id,
            'text': message,
            'parse_mode': 'HTML',
            'disable_web_page_preview': True
        }
        if inline_keyboard:
            payload['reply_markup'] = {'inline_keyboard': inline_keyboard}
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(f"{self.base_url}/sendMessage", json=payload) as response:
                    pass
        except Exception:
            pass


class TelegramController:
    """
    Простейший контроллер через Telegram (long polling без сторонних библиотек).
    Команды: /start /stop /status /positions /close <symbol> /close_all /help /stats
    """
    
    def __init__(self, bot):
        self.bot = bot
        self.token = config.TG_BOT_TOKEN
        self.chat_id = str(config.TG_CHAT_ID) if config.TG_CHAT_ID else None
        self.base_url = f"https://api.telegram.org/bot{self.token}"
        self.offset = None
        self.session = None

    async def send(self, text, keyboard=False, inline_keyboard=None):
        """Отправить сообщение в Telegram."""
        if not self.token or not self.chat_id: 
            return
        payload = {
            "chat_id": self.chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True
        }
        if inline_keyboard:
            payload["reply_markup"] = {"inline_keyboard": inline_keyboard}
        elif keyboard:
            payload["reply_markup"] = {
                "keyboard": [
                    ["/start", "/stop"],
                    ["/status", "/positions"],
                    ["/stats", "/help"],
                ],
                "resize_keyboard": True
            }
        try:
            async with self.session.post(f"{self.base_url}/sendMessage", json=payload) as resp:
                if resp.status != 200 and config.CONSOLE_LOG:
                    print(f"{Fore.YELLOW}⚠️ TG send error: {resp.status}{Style.RESET_ALL}")
        except Exception as e:
            if config.CONSOLE_LOG:
                print(f"{Fore.YELLOW}⚠️ TG send exception: {e}{Style.RESET_ALL}")
    
    def _format_duration(self, seconds):
        """Форматировать длительность в читаемый вид."""
        if seconds < 60:
            return f"{int(seconds)}с"
        elif seconds < 3600:
            return f"{int(seconds // 60)}м {int(seconds % 60)}с"
        else:
            hours = int(seconds // 3600)
            minutes = int((seconds % 3600) // 60)
            return f"{hours}ч {minutes}м"
    
    def _format_time(self, timestamp):
        """Форматировать время открытия позиции."""
        dt = datetime.fromtimestamp(timestamp)
        now = datetime.now()
        diff = now - dt
        
        if diff.days > 0:
            return dt.strftime("%d.%m %H:%M")
        elif diff.seconds < 3600:
            return f"{int(diff.seconds // 60)}м назад"
        else:
            return dt.strftime("%H:%M")

    async def handle_command(self, text: str):
        """Обработка команд Telegram."""
        low = text.lower().strip()
        if low == "/start":
            self.bot.resume()
            await self.send("▶️ Сканер запущен", keyboard=True)
            return
        if low == "/stop":
            self.bot.pause()
            await self.send("⏸ Сканер остановлен", keyboard=True)
            return
        if low == "/status":
            # Статус работы
            status_emoji = "⏸" if self.bot.paused else "✅"
            status_text = "Пауза" if self.bot.paused else "Активен"
            
            # Режим работы
            mode = "WebSocket" if getattr(self.bot, 'use_websocket', False) else "REST"
            mode_emoji = "⚡" if mode == "WebSocket" else "🔄"
            
            # Активная стратегия
            active_strategy = "spike"
            if hasattr(self.bot, 'strategy_router') and self.bot.strategy_router:
                active_strategy = self.bot.strategy_router.get_active_strategy_name()
            strategy_names = {
                'spike': '⚡ Spike',
                'range': '📊 Range Trading',
                'mean_reversion': '🔄 Mean Reversion',
                'micro_trend': '📈 Micro-Trend'
            }
            strategy_display = strategy_names.get(active_strategy, active_strategy)
            
            # Информация о балансе и позициях
            if config.PAPER_TRADING:
                free_balance = self.bot.executor.paper_balance
                locked_margin = getattr(self.bot.executor, 'locked_margin', 0.0)
                equity = free_balance + locked_margin
                open_positions = len(self.bot.executor.paper_positions)
                
                # Расчет общего PnL открытых позиций
                total_unrealized_pnl = 0.0
                try:
                    if hasattr(self.bot, 'exchange'):
                        tickers = await self.bot.exchange.fetch_tickers()
                    else:
                        tickers = getattr(self.bot, 'current_tickers', {})
                    
                    for sym, pos in self.bot.executor.paper_positions.items():
                        entry_price = pos.get('entry', 0)
                        current_price = tickers.get(sym, {}).get('last', entry_price) if tickers else entry_price
                        stake = pos.get('stake', 0)
                        if entry_price > 0:
                            pnl_pct = ((current_price - entry_price) / entry_price * 100)
                            total_unrealized_pnl += stake * (pnl_pct / 100)
                except Exception:
                    pass
                
                pnl_emoji = "🟢" if total_unrealized_pnl >= 0 else "🔴"
                pnl_sign = "+" if total_unrealized_pnl >= 0 else ""
                
                msg = (
                    f"<b>📊 Статус бота</b>\n"
                    f"━━━━━━━━━━━━━━━━━━\n"
                    f"{status_emoji} <b>Состояние:</b> {status_text}\n"
                    f"{mode_emoji} <b>Режим:</b> {mode}\n"
                    f"🎯 <b>Стратегия:</b> {strategy_display}\n"
                    f"\n"
                    f"<b>💰 Финансы (Paper)</b>\n"
                    f"💵 Свободно: <b>${free_balance:.2f}</b>\n"
                    f"🔒 Заблокировано: <b>${locked_margin:.2f}</b>\n"
                    f"📈 Equity: <b>${equity:.2f}</b>\n"
                    f"{pnl_emoji} Нереализованный PnL: <b>{pnl_sign}${total_unrealized_pnl:.2f}</b>\n"
                    f"\n"
                    f"<b>📂 Позиции</b>\n"
                    f"📊 Открыто: <b>{open_positions}</b>\n"
                    f"📋 Максимум: {config.MAX_OPEN_POSITIONS}"
                )
            else:
                msg = (
                    f"<b>📊 Статус бота</b>\n"
                    f"━━━━━━━━━━━━━━━━━━\n"
                    f"{status_emoji} <b>Состояние:</b> {status_text}\n"
                    f"{mode_emoji} <b>Режим:</b> {mode}\n"
                    f"🎯 <b>Стратегия:</b> {strategy_display}\n"
                    f"💰 <b>Режим:</b> REAL TRADING\n"
                    f"📊 Открыто позиций: <b>{len(self.bot.executor.paper_positions)}</b>"
                )
            
            await self.send(msg, keyboard=True)
            return
        if low == "/positions":
            if not self.bot.executor.paper_positions:
                await self.send("📭 Позиции отсутствуют")
                return
            
            # Получаем текущие цены для расчета PnL
            try:
                if hasattr(self.bot, 'exchange'):
                    tickers = await self.bot.exchange.fetch_tickers()
                else:
                    tickers = getattr(self.bot, 'current_tickers', {})
            except Exception:
                tickers = {}
            
            # Формируем сообщения с inline кнопками
            positions_list = []
            inline_buttons = []
            
            for idx, (sym, pos) in enumerate(self.bot.executor.paper_positions.items(), start=1):
                stake = pos.get('stake', config.DEPOSIT_PER_TRADE)
                entry_price = pos.get('entry', 0)
                current_price = tickers.get(sym, {}).get('last', entry_price) if tickers else entry_price
                
                # Расчет PnL
                pnl_pct = ((current_price - entry_price) / entry_price * 100) if entry_price > 0 else 0.0
                pnl_amount = stake * (pnl_pct / 100)
                
                # Форматирование PnL с цветом
                pnl_emoji = "🟢" if pnl_pct >= 0 else "🔴"
                pnl_sign = "+" if pnl_pct >= 0 else ""
                
                # Время открытия
                start_time = pos.get('start_time', time.time())
                duration = time.time() - start_time
                time_str = self._format_time(start_time)
                duration_str = self._format_duration(duration)
                
                # Ссылка на график
                chart_link = self.bot.executor.build_chart_link(sym)
                pair_label = sym.split(':')[0]
                
                # Формируем блок позиции
                pos_block = (
                    f"<b>{idx}. {pair_label}</b>\n"
                    f"━━━━━━━━━━━━━━━━━━\n"
                    f"💰 Сумма: <b>${stake:.2f}</b>\n"
                    f"🎯 Entry: <code>{entry_price:.6f}</code>\n"
                    f"📊 Текущая: <code>{current_price:.6f}</code>\n"
                    f"{pnl_emoji} PnL: <b>{pnl_sign}{pnl_pct:.2f}%</b> ({pnl_sign}${pnl_amount:.2f})\n"
                    f"🛡 SL: <code>{pos['sl']:.6f}</code>\n"
                    f"🏁 TP: <code>{pos['tp']:.6f}</code>\n"
                    f"⏰ Открыта: {time_str} ({duration_str})"
                )
                positions_list.append(pos_block)
                
                # Кнопки для каждой позиции
                inline_buttons.append([
                    {
                        "text": f"🚪 Закрыть {pair_label}",
                        "callback_data": f"close_{sym}"
                    },
                    {
                        "text": "📈 График",
                        "url": chart_link
                    }
                ])
            
            # Добавляем кнопку закрыть все в конце
            if len(inline_buttons) > 0:
                inline_buttons.append([
                    {
                        "text": "⚠️ Закрыть все позиции",
                        "callback_data": "close_all"
                    }
                ])
            
            msg = "📂 <b>Открытые позиции</b> (" + str(len(self.bot.executor.paper_positions)) + ")\n\n" + "\n\n".join(positions_list)
            await self.send(msg, inline_keyboard=inline_buttons)
            return
        if low.startswith("/close_all"):
            # Получаем тикеры через exchange или из кеша бота
            if hasattr(self.bot, 'exchange'):
                tickers = await self.bot.exchange.fetch_tickers()
            else:
                tickers = getattr(self.bot, 'current_tickers', {})
            await self.bot.executor.force_close_all(tickers, reason="tg_close_all")
            await self.send("⚠️ Все позиции закрыты по команде")
            return
        if low.startswith("/close"):
            parts = low.split()
            if len(parts) < 2:
                await self.send("Формат: /close SYMBOL (пример: /close btc/usdt:usdt)")
                return
            target = parts[1].upper()
            if hasattr(self.bot, 'exchange'):
                tickers = await self.bot.exchange.fetch_tickers()
            else:
                tickers = getattr(self.bot, 'current_tickers', {})
            ok = await self.bot.executor.force_close_symbol(target, tickers, reason="tg_close_one")
            await self.send("Закрытие запрошено" if ok else "Позиция не найдена или нет цены")
            return
        if low.startswith("/strategy"):
            parts = low.split()
            if len(parts) == 1:
                # Показать список доступных стратегий
                if hasattr(self.bot, 'strategy_router') and self.bot.strategy_router:
                    available = self.bot.strategy_router.get_available_strategies()
                    active = self.bot.strategy_router.get_active_strategy_name()
                    
                    strategy_names = {
                        'spike': '⚡ Spike (всплески объема)',
                        'range': '📊 Range Trading (торговля в диапазоне)',
                        'mean_reversion': '🔄 Mean Reversion (откат к среднему)',
                        'micro_trend': '📈 Micro-Trend (микро-тренды)'
                    }
                    
                    msg = "<b>🎯 Доступные стратегии</b>\n━━━━━━━━━━━━━━━━━━\n"
                    for name, enabled in available.items():
                        status = "✅" if enabled else "❌"
                        display_name = strategy_names.get(name, name)
                        active_mark = " 👈 <b>АКТИВНА</b>" if name == active else ""
                        msg += f"{status} {display_name}{active_mark}\n"
                    
                    msg += "\n💡 Используйте: <code>/strategy NAME</code> для переключения"
                    msg += "\n\n📝 Доступные названия: <code>spike</code>, <code>range</code>, <code>mean_reversion</code>, <code>micro_trend</code>"
                    await self.send(msg)
                else:
                    await self.send("⚠️ Strategy Router не инициализирован")
                return
            else:
                # Переключить стратегию
                strategy_name = parts[1].lower()
                if hasattr(self.bot, 'strategy_router') and self.bot.strategy_router:
                    # Проверяем открытые сделки
                    open_positions = self.bot.executor.paper_positions
                    if open_positions:
                        await self.send("⚠️ <b>Закройте все сделки, остановите бота и переключите стратегию</b>")
                        return
                    
                    # Переключаем стратегию с проверкой и обнулением статистики
                    success, error_msg = self.bot.strategy_router.set_active_strategy(
                        strategy_name, 
                        executor=self.bot.executor,
                        storage=self.bot.storage
                    )
                    if success:
                        strategy_names = {
                            'spike': '⚡ Spike',
                            'range': '📊 Range Trading',
                            'mean_reversion': '🔄 Mean Reversion',
                            'micro_trend': '📈 Micro-Trend'
                        }
                        display_name = strategy_names.get(strategy_name, strategy_name)
                        await self.send(f"✅ Стратегия переключена на: <b>{display_name}</b>\n📊 Статистика и баланс обнулены")
                    else:
                        await self.send(f"❌ {error_msg or 'Не удалось переключить стратегию. Проверьте имя или что стратегия включена.'}")
                else:
                    await self.send("⚠️ Strategy Router не инициализирован")
                return
        if low == "/help":
            help_msg = (
                "<b>🤖 Команды бота</b>\n"
                "━━━━━━━━━━━━━━━━━━\n"
                "▶️ <code>/start</code> - Запустить сканер\n"
                "⏸ <code>/stop</code> - Остановить сканер\n"
                "📊 <code>/status</code> - Статус бота и баланс\n"
                "📂 <code>/positions</code> - Открытые позиции\n"
                "📈 <code>/stats</code> - Статистика сигналов и сделок\n"
                "🎯 <code>/strategy</code> - Список стратегий\n"
                "🎯 <code>/strategy NAME</code> - Переключить стратегию (spike, range, mean_reversion, micro_trend)\n"
                "🚪 <code>/close SYMBOL</code> - Закрыть позицию\n"
                "🗑️ <code>/clear</code> - Очистить статистику и баланс\n"
                "ℹ️ <code>/help</code> - Эта справка"
            )
            await self.send(help_msg)
            return
        if low == "/stats":
            try:
                # Получаем статистику по текущей стратегии
                current_strategy = None
                if hasattr(self.bot, 'strategy_router') and self.bot.strategy_router:
                    current_strategy = self.bot.strategy_router.get_active_strategy_name()
                
                stats = self.bot.storage.get_stats(strategy=current_strategy if config.PAPER_TRADING else None)
                sigs = stats.get("signals", {})
                trades = stats.get("trades", {})
                avg = stats.get("avg_pnl", 0.0)
                open_cnt = stats.get("open_positions", 0)
                winrate = stats.get("winrate", 0.0)
                wins = stats.get("wins", 0)
                losses = stats.get("losses", 0)
                total_trades = wins + losses
                health = self.bot.storage.get_health()
                
                # Форматирование времени heartbeat
                hb_age = health.get("age_sec")
                if hb_age is not None:
                    if hb_age < 60:
                        hb_str = f"{hb_age:.1f}с"
                    elif hb_age < 3600:
                        hb_str = f"{int(hb_age // 60)}м {int(hb_age % 60)}с"
                    else:
                        hb_str = f"{int(hb_age // 3600)}ч {int((hb_age % 3600) // 60)}м"
                    hb_status = "🟢" if hb_age < 60 else "🟡"
                else:
                    hb_str = "n/a"
                    hb_status = "🔴"
                
                # Режим работы
                mode = "WebSocket" if getattr(self.bot, 'use_websocket', False) else "REST"
                mode_emoji = "⚡" if mode == "WebSocket" else "🔄"
                
                # Статистика сигналов
                accepted = sigs.get('accepted', 0)
                rejected = sigs.get('rejected', 0)
                total_signals = accepted + rejected
                accept_rate = (accepted / total_signals * 100) if total_signals > 0 else 0.0
                
                # Статистика сделок
                winrate_emoji = "🟢" if winrate >= 50 else "🟡" if winrate >= 30 else "🔴"
                avg_emoji = "🟢" if avg >= 0 else "🔴"
                avg_sign = "+" if avg >= 0 else ""
                
                # Баланс (если paper trading)
                bal_section = ""
                if config.PAPER_TRADING:
                    free_balance = self.bot.executor.paper_balance
                    locked_margin = getattr(self.bot.executor, 'locked_margin', 0.0)
                    equity = free_balance + locked_margin
                    bal_section = (
                        f"\n<b>💰 Баланс (Paper)</b>\n"
                        f"💵 Свободно: <b>${free_balance:.2f}</b>\n"
                        f"🔒 Заблокировано: <b>${locked_margin:.2f}</b>\n"
                        f"📈 Equity: <b>${equity:.2f}</b>\n"
                    )
                
                # WebSocket метрики (если доступны)
                ws_section = ""
                if hasattr(self.bot, 'websocket_client') and self.bot.websocket_client:
                    latency = getattr(self.bot.websocket_client, 'last_latency_ms', None)
                    if latency is not None:
                        latency_emoji = "🟢" if latency < 50 else "🟡" if latency < 100 else "🔴"
                        ws_section = (
                            f"\n<b>⚡ WebSocket</b>\n"
                            f"{latency_emoji} Latency: <b>{latency:.1f}ms</b>\n"
                        )
                
                # Z-Score метрики (если доступны)
                zscore_section = ""
                if hasattr(self.bot, 'volume_spike_detector') and self.bot.volume_spike_detector:
                    # Получаем все символы из текущих подписок WebSocket (если доступен)
                    all_zscores = {}
                    symbols_to_check = []
                    
                    # Приоритет: символы из текущих подписок WebSocket
                    if hasattr(self.bot, 'websocket_client') and self.bot.websocket_client:
                        symbols_to_check = list(getattr(self.bot.websocket_client, 'symbols', []))
                        # Отладочное логирование (только если CONSOLE_LOG включен)
                        if config.CONSOLE_LOG:
                            if symbols_to_check:
                                print(f"{Fore.CYAN}📋 /stats: найдено {len(symbols_to_check)} символов в websocket_client.symbols: {[s.split(':')[0] for s in symbols_to_check[:5]]}{'...' if len(symbols_to_check) > 5 else ''}{Style.RESET_ALL}")
                            else:
                                print(f"{Fore.YELLOW}⚠️ /stats: websocket_client.symbols пуст!{Style.RESET_ALL}")
                    
                    # Fallback: символы из sliding_window
                    if not symbols_to_check and hasattr(self.bot, 'sliding_window') and self.bot.sliding_window:
                        current_time = time.time()
                        all_volumes = self.bot.sliding_window.get_all_volumes(current_time)
                        symbols_to_check = list(all_volumes.keys())
                    
                    # Получаем Z-Score для всех символов
                    for symbol in symbols_to_check:
                        zscore = self.bot.volume_spike_detector.get_zscore(symbol)
                        # Включаем все символы, даже если Z-Score еще не рассчитан (показываем 0.00)
                        all_zscores[symbol] = zscore if zscore is not None else 0.0
                    
                    # Если нет символов из подписок, используем current_zscores как fallback
                    if not all_zscores:
                        zscores = getattr(self.bot.volume_spike_detector, 'current_zscores', {})
                        all_zscores = {sym: (zscore if zscore is not None else 0.0) for sym, zscore in zscores.items()}
                    
                    if all_zscores:
                        zscore_lines = []
                        # Сортируем по убыванию Z-Score (по модулю для отрицательных) и берем топ-5
                        sorted_zscores = sorted(all_zscores.items(), key=lambda x: abs(x[1]), reverse=True)[:5]
                        for sym, zscore in sorted_zscores:
                            if zscore == 0.0:
                                # Если Z-Score еще не рассчитан, показываем серым
                                zscore_emoji = "⚪"
                                zscore_display = "0.00"
                            else:
                                zscore_emoji = "🔥" if zscore > 3 else "⚡" if zscore > 2 else "📊"
                                zscore_display = f"{zscore:.2f}"
                            zscore_lines.append(f"{zscore_emoji} {sym.split(':')[0]}: <b>{zscore_display}</b>")
                        if zscore_lines:
                            # Динамический заголовок с реальным количеством
                            count = len(zscore_lines)
                            top_label = f"топ-{count}" if count < 5 else "топ-5"
                            zscore_section = (
                                f"\n<b>📊 Z-Score ({top_label})</b>\n"
                                + "\n".join(zscore_lines) + "\n"
                            )
                
                # Информация о стратегии (если paper trading)
                strategy_section = ""
                if config.PAPER_TRADING and current_strategy:
                    strategy_names = {
                        'spike': '⚡ Spike',
                        'range': '📊 Range Trading',
                        'mean_reversion': '🔄 Mean Reversion',
                        'micro_trend': '📈 Micro-Trend'
                    }
                    strategy_display = strategy_names.get(current_strategy, current_strategy)
                    strategy_section = f"🎯 <b>Стратегия:</b> {strategy_display}\n"
                
                # Формируем сообщение
                msg = (
                    f"<b>📈 Статистика</b>\n"
                    f"━━━━━━━━━━━━━━━━━━\n"
                    f"{mode_emoji} <b>Режим:</b> {mode}\n"
                    f"{strategy_section}"
                    f"{hb_status} <b>Heartbeat:</b> {hb_str}\n"
                    f"\n"
                    f"<b>📡 Сигналы</b>\n"
                    f"✅ Принято: <b>{accepted}</b>\n"
                    f"❌ Отклонено: <b>{rejected}</b>\n"
                    f"📊 Всего: <b>{total_signals}</b>\n"
                    f"📈 Принятие: <b>{accept_rate:.1f}%</b>\n"
                    f"\n"
                    f"<b>💼 Сделки</b>\n"
                    f"✅ Win: <b>{wins}</b>\n"
                    f"❌ Loss: <b>{losses}</b>\n"
                    f"📊 Всего: <b>{total_trades}</b>\n"
                    f"{winrate_emoji} Winrate: <b>{winrate:.1f}%</b>\n"
                    f"{avg_emoji} Средний PnL: <b>{avg_sign}{avg:.2f}%</b>\n"
                    f"📂 Открыто: <b>{open_cnt}</b>\n"
                    f"{bal_section}"
                    f"{ws_section}"
                    f"{zscore_section}"
                )
                
                await self.send(msg)
            except Exception as e:
                if config.CONSOLE_LOG:
                    print(f"{Fore.YELLOW}⚠️ TG stats error: {e}{Style.RESET_ALL}")
                try:
                    self.bot.storage.log_event("error", "tg_stats_failed", {"error": str(e)})
                except Exception:
                    pass
                await self.send("❌ Не удалось получить статистику: хранилище недоступно")
            return
        if low == "/clear":
            # Проверяем открытые сделки
            open_positions = self.bot.executor.paper_positions
            if open_positions:
                await self.send("⚠️ <b>Закройте все сделки перед очисткой статистики</b>")
                return
            
            # Очищаем статистику и баланс
            try:
                # Получаем текущую стратегию
                current_strategy = None
                if hasattr(self.bot, 'strategy_router') and self.bot.strategy_router:
                    current_strategy = self.bot.strategy_router.get_active_strategy_name()
                
                # Очищаем статистику текущей стратегии
                if current_strategy:
                    self.bot.storage.reset_stats_by_strategy(current_strategy)
                else:
                    self.bot.storage.reset_stats()
                
                # Обнуляем баланс
                if config.PAPER_TRADING:
                    self.bot.executor.paper_balance = config.PAPER_START_BALANCE
                    self.bot.executor.locked_margin = 0.0
                
                await self.send("✅ <b>Статистика и баланс очищены</b>")
            except Exception as e:
                if config.CONSOLE_LOG:
                    print(f"{Fore.YELLOW}⚠️ TG clear error: {e}{Style.RESET_ALL}")
                await self.send(f"❌ Ошибка при очистке: {str(e)}")
            return
        await self.send("Неизвестная команда. /help", keyboard=True)

    async def handle_callback(self, callback_data: str, message_id: int):
        """Обработка callback от inline кнопок."""
        try:
            if callback_data == "close_all":
                # Получаем тикеры
                if hasattr(self.bot, 'exchange'):
                    tickers = await self.bot.exchange.fetch_tickers()
                else:
                    tickers = getattr(self.bot, 'current_tickers', {})
                await self.bot.executor.force_close_all(tickers, reason="tg_close_all")
                await self.send("⚠️ Все позиции закрыты по команде")
                return
            
            if callback_data.startswith("close_"):
                symbol = callback_data.replace("close_", "").upper()
                # Получаем тикеры
                if hasattr(self.bot, 'exchange'):
                    tickers = await self.bot.exchange.fetch_tickers()
                else:
                    tickers = getattr(self.bot, 'current_tickers', {})
                ok = await self.bot.executor.force_close_symbol(symbol, tickers, reason="tg_close_one")
                if ok:
                    await self.send(f"✅ Позиция {symbol} закрыта")
                else:
                    await self.send(f"❌ Позиция {symbol} не найдена или нет цены")
                return
            
            if callback_data == "show_positions":
                # Показать позиции (вызываем команду /positions)
                await self.handle_command("/positions")
                return
            
            if callback_data == "show_stats":
                # Показать статистику (вызываем команду /stats)
                await self.handle_command("/stats")
                return
        except Exception as e:
            if config.CONSOLE_LOG:
                print(f"{Fore.YELLOW}⚠️ TG callback error: {e}{Style.RESET_ALL}")
            await self.send(f"❌ Ошибка: {str(e)}")
    
    async def answer_callback_query(self, callback_query_id: str, text: str = ""):
        """Ответить на callback query."""
        if not self.token:
            return
        try:
            payload = {
                "callback_query_id": callback_query_id,
                "text": text,
                "show_alert": False
            }
            async with self.session.post(f"{self.base_url}/answerCallbackQuery", json=payload) as resp:
                pass
        except Exception:
            pass

    async def run(self):
        """Запуск long polling для Telegram."""
        if not self.token or not self.chat_id:
            return
        async with aiohttp.ClientSession() as session:
            self.session = session
            await self.send(
                "🤖 Контроллер онлайн. Используйте /start /stop /status /positions /stats /help",
                keyboard=True
            )
            while True:
                try:
                    params = {"timeout": 20, "allowed_updates": ["message", "callback_query"]}
                    if self.offset is not None:
                        params["offset"] = self.offset
                    async with session.get(
                        f"{self.base_url}/getUpdates",
                        params=params,
                        timeout=25
                    ) as resp:
                        if resp.status != 200:
                            await asyncio.sleep(1)
                            continue
                        data = await resp.json()
                        for upd in data.get("result", []):
                            self.offset = upd["update_id"] + 1
                            
                            # Обработка callback_query (inline кнопки)
                            callback = upd.get("callback_query")
                            if callback:
                                chat_id = str(callback.get("message", {}).get("chat", {}).get("id"))
                                if self.chat_id and chat_id != str(self.chat_id):
                                    continue
                                callback_data = callback.get("data")
                                callback_id = callback.get("id")
                                message_id = callback.get("message", {}).get("message_id")
                                
                                if callback_data:
                                    await self.answer_callback_query(callback_id, "Обработка...")
                                    await self.handle_callback(callback_data, message_id)
                                continue
                            
                            # Обработка обычных сообщений
                            msg = upd.get("message") or {}
                            if not msg: 
                                continue
                            if self.chat_id and str(msg.get("chat", {}).get("id")) != str(self.chat_id): 
                                continue
                            text = msg.get("text")
                            if not text: 
                                continue
                            await self.handle_command(text)
                except Exception as e:
                    if config.CONSOLE_LOG:
                        print(f"{Fore.YELLOW}⚠️ TG controller error: {e}{Style.RESET_ALL}")
                await asyncio.sleep(1)

