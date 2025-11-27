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
        self.base_url = f"https://api.telegram.org/bot{self.token}/sendMessage"

    async def send_alert(self, message):
        """Отправить алерт в Telegram."""
        if not self.token: 
            return
        payload = {
            'chat_id': self.chat_id,
            'text': message,
            'parse_mode': 'HTML',
            'disable_web_page_preview': True
        }
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(self.base_url, json=payload) as response:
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
                    ["/close_all", "/stats"],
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
            status = "⏸ Пауза" if self.bot.paused else "✅ Активен"
            bal_line = (
                f"Бумажный баланс: {self.bot.executor.paper_balance:.2f}" 
                if config.PAPER_TRADING 
                else "Режим: REAL (баланс по бирже)"
            )
            # Проверяем реальный режим из движка
            mode_line = "Режим: WebSocket" if getattr(self.bot, 'use_websocket', False) else "Режим: REST"
            await self.send(
                f"{status}\n{bal_line}\nОткрыто бумажных позиций: {len(self.bot.executor.paper_positions)}\n{mode_line}",
                keyboard=True
            )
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
        if low == "/help":
            await self.send("Доступно: /start /stop /status /positions /close <symbol> /close_all /stats")
            return
        if low == "/stats":
            try:
                stats = self.bot.storage.get_stats()
                sigs = stats.get("signals", {})
                trades = stats.get("trades", {})
                avg = stats.get("avg_pnl", 0.0)
                open_cnt = stats.get("open_positions", 0)
                winrate = stats.get("winrate", 0.0)
                wins = stats.get("wins", 0)
                losses = stats.get("losses", 0)
                health = self.bot.storage.get_health()
                hb = f"{health['age_sec']:.1f}s" if health.get("age_sec") is not None else "n/a"
                bal_line = (
                    f"Бумажный баланс: {self.bot.executor.paper_balance:.2f}" 
                    if config.PAPER_TRADING 
                    else "Режим: REAL"
                )
                
                # WebSocket метрики (если доступны)
                ws_info = ""
                mode = "WebSocket" if getattr(self.bot, 'use_websocket', False) else "REST"
                if hasattr(self.bot, 'websocket_client') and self.bot.websocket_client:
                    latency = getattr(self.bot.websocket_client, 'last_latency_ms', None)
                    if latency is not None:
                        ws_info = f"\nWebSocket Latency: {latency:.1f}ms"
                
                # Z-Score метрики (если доступны)
                zscore_info = ""
                if hasattr(self.bot, 'volume_spike_detector') and self.bot.volume_spike_detector:
                    # Получаем текущие Z-Score для активных символов
                    zscores = getattr(self.bot.volume_spike_detector, 'current_zscores', {})
                    if zscores:
                        zscore_lines = []
                        for sym, zscore in list(zscores.items())[:5]:  # Показываем топ-5
                            zscore_lines.append(f"{sym}: {zscore:.2f}")
                        zscore_info = f"\nZ-Score (топ-5): {', '.join(zscore_lines)}"
                
                msg = (
                    f"📊 Статистика ({mode})\n"
                    f"Сигналы: принято {sigs.get('accepted',0)}, отказано {sigs.get('rejected',0)}\n"
                    f"Сделки: win {wins} / loss {losses} | winrate {winrate:.1f}%\n"
                    f"Результаты: {trades}\n"
                    f"Средний PnL: {avg:.2f}%\n"
                    f"Открыто позиций: {open_cnt}\n"
                    f"{bal_line}\n"
                    f"Heartbeat: {hb}"
                    f"{ws_info}"
                    f"{zscore_info}"
                )
                await self.send(msg)
            except Exception as e:
                if config.CONSOLE_LOG:
                    print(f"{Fore.YELLOW}⚠️ TG stats error: {e}{Style.RESET_ALL}")
                try:
                    self.bot.storage.log_event("error", "tg_stats_failed", {"error": str(e)})
                except Exception:
                    pass
                await self.send("Не удалось получить статистику: хранилище недоступно")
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
                "🤖 Контроллер онлайн. Используйте /start /stop /status /positions /close /close_all",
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

