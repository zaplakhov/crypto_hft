import asyncio
import os
import aiohttp
import ccxt.async_support as ccxt
import pandas as pd
import numpy as np
import time
import json
import config
from datetime import datetime
from colorama import Fore, Style, init
from storage import Storage
from storage_pg import PGStorage
import re

# Force ANSI colors even when stdout is not a TTY (e.g., systemd journal) if env is set
if os.getenv("COLORAMA_FORCE_COLOR"):
    init(autoreset=True, strip=False, convert=False)
else:
    init(autoreset=True)

# Timestamp every log line; keep the same ANSI color as the first argument (if any)
ANSI_PREFIX_RE = re.compile(r'(\x1b\[[0-9;]*m)')
import builtins
_builtin_print = builtins.print
def ts_print(*args, **kwargs):
    timestamp = datetime.now().strftime("%b %d %H:%M:%S")
    prefix = f"[{timestamp}]"
    if args and isinstance(args[0], str):
        m = ANSI_PREFIX_RE.search(args[0])
        if m:
            color = m.group(1)
            prefix = f"{color}{prefix}{Style.RESET_ALL}"
    _builtin_print(prefix, *args, **kwargs)
print = ts_print

# --- 1. NOTIFIER ---
class TelegramNotifier:
    def __init__(self):
        self.token = config.TG_BOT_TOKEN
        self.chat_id = config.TG_CHAT_ID
        self.base_url = f"https://api.telegram.org/bot{self.token}/sendMessage"

    async def send_alert(self, message):
        if not self.token: return
        payload = {'chat_id': self.chat_id, 'text': message, 'parse_mode': 'HTML', 'disable_web_page_preview': True}
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(self.base_url, json=payload) as response: pass
        except Exception: pass


class TelegramController:
    """
    Простейший контроллер через Telegram (long polling без сторонних библиотек).
    Команды: /start /stop /status /positions /close <symbol> /close_all /help
    """
    def __init__(self, bot):
        self.bot = bot
        self.token = config.TG_BOT_TOKEN
        self.chat_id = str(config.TG_CHAT_ID) if config.TG_CHAT_ID else None
        self.base_url = f"https://api.telegram.org/bot{self.token}"
        self.offset = None
        self.session = None

    async def send(self, text, keyboard=False):
        if not self.token or not self.chat_id: return
        payload = {
            "chat_id": self.chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True
        }
        if keyboard:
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

    async def handle_command(self, text: str):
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
            bal_line = f"Бумажный баланс: {self.bot.executor.paper_balance:.2f}" if config.PAPER_TRADING else "Режим: REAL (баланс по бирже)"
            await self.send(f"{status}\n{bal_line}\nОткрыто бумажных позиций: {len(self.bot.executor.paper_positions)}", keyboard=True)
            return
        if low == "/positions":
            if not self.bot.executor.paper_positions:
                await self.send("Позиции отсутствуют")
                return
            lines = []
            for idx, (sym, pos) in enumerate(self.bot.executor.paper_positions.items(), start=1):
                stake = pos.get('stake', config.DEPOSIT_PER_TRADE)
                lines.append(
                    f"<b>{idx}. {sym}</b>\n"
                    f"   💵 Сумма: <b>${stake:.2f}</b>\n"
                    f"   🎯 Entry: <code>{pos['entry']}</code>\n"
                    f"   🛡 SL:    <code>{pos['sl']:.4f}</code>\n"
                    f"   🏁 TP:    <code>{pos['tp']:.4f}</code>\n"
                    f"   🚪 Закрыть: <code>/close {sym.lower()}</code>"
                )
            msg = "📂 <b>Открытые позиции</b>\n\n" + "\n\n".join(lines)
            await self.send(msg)
            return
        if low.startswith("/close_all"):
            tickers = await self.bot.exchange.fetch_tickers()
            await self.bot.executor.force_close_all(tickers, reason="tg_close_all")
            await self.send("⚠️ Все позиции закрыты по команде")
            return
        if low.startswith("/close"):
            parts = low.split()
            if len(parts) < 2:
                await self.send("Формат: /close SYMBOL (пример: /close btc/usdt:usdt)")
                return
            target = parts[1].upper()
            tickers = await self.bot.exchange.fetch_tickers()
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
                bal_line = f"Бумажный баланс: {self.bot.executor.paper_balance:.2f}" if config.PAPER_TRADING else "Режим: REAL"
                msg = (
                    "📊 Статистика\n"
                    f"Сигналы: принято {sigs.get('accepted',0)}, отказано {sigs.get('rejected',0)}\n"
                    f"Сделки: win {wins} / loss {losses} | winrate {winrate:.1f}%\n"
                    f"Результаты: {trades}\n"
                    f"Средний PnL: {avg:.2f}%\n"
                    f"Открыто позиций: {open_cnt}\n"
                    f"{bal_line}\n"
                    f"Heartbeat: {hb}"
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

    async def run(self):
        if not self.token or not self.chat_id:
            return
        async with aiohttp.ClientSession() as session:
            self.session = session
            await self.send("🤖 Контроллер онлайн. Используйте /start /stop /status /positions /close /close_all", keyboard=True)
            while True:
                try:
                    params = {"timeout": 20, "allowed_updates": ["message"]}
                    if self.offset is not None:
                        params["offset"] = self.offset
                    async with session.get(f"{self.base_url}/getUpdates", params=params, timeout=25) as resp:
                        if resp.status != 200:
                            await asyncio.sleep(1)
                            continue
                        data = await resp.json()
                        for upd in data.get("result", []):
                            self.offset = upd["update_id"] + 1
                            msg = upd.get("message") or {}
                            if not msg: continue
                            if self.chat_id and str(msg.get("chat", {}).get("id")) != str(self.chat_id): 
                                continue
                            text = msg.get("text")
                            if not text: continue
                            await self.handle_command(text)
                except Exception as e:
                    if config.CONSOLE_LOG:
                        print(f"{Fore.YELLOW}⚠️ TG controller error: {e}{Style.RESET_ALL}")
                await asyncio.sleep(1)

# --- 2. TA ---
class ManualTA:
    @staticmethod
    def calculate_rsi(series, period=14):
        delta = series.diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
        rs = gain / loss
        rsi = 100 - (100 / (1 + rs))
        return rsi.fillna(50)

    @staticmethod
    def calculate_atr(df, period=14):
        high_low = df['high'] - df['low']
        high_close = np.abs(df['high'] - df['close'].shift())
        low_close = np.abs(df['low'] - df['close'].shift())
        ranges = pd.concat([high_low, high_close, low_close], axis=1)
        return np.max(ranges, axis=1).rolling(window=period).mean().fillna(0)

    @staticmethod
    def calculate_ema(series, span):
        return series.ewm(span=span, adjust=False).mean()

# --- 3. SUPPLY ---
class SupplyMonitor:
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
                with open(self.file, 'r') as f: return json.load(f)
            except: return {}
        return {}

    def _save_data(self):
        with open(self.file, 'w') as f:
            json.dump(self.data, f, indent=4)

    def get_cg_id(self, symbol):
        clean_symbol = symbol.split('/')[0]
        return self.id_map.get(clean_symbol, clean_symbol.lower())

    async def check_inflation(self, symbol):
        if not config.CHECK_SUPPLY: return True, "Disabled"
        if config.TESTNET_MODE: return True, "Testnet Skip"
        
        cg_id = self.get_cg_id(symbol)
        url = f"https://api.coingecko.com/api/v3/coins/{cg_id}?localization=false&tickers=false&market_data=true&community_data=false&developer_data=false"
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, timeout=5) as response:
                    if response.status != 200: return True, "CG Error"
                    data = await response.json()
                    if 'market_data' not in data or 'circulating_supply' not in data['market_data']: return True, "No Data"
                    
                    current_supply = data['market_data']['circulating_supply']
                    if not current_supply: return True, "Zero Supply"
                    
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
                                    print(f"{Fore.RED}🚫 {clean_symbol} Supply Spike: {last_check['supply']:,.0f} -> {current_supply:,.0f}{Style.RESET_ALL}")
                            else:
                                self.data[clean_symbol] = {'supply': current_supply, 'timestamp': time.time()}
                                self._save_data()
                    else:
                        self.data[clean_symbol] = {'supply': current_supply, 'timestamp': time.time()}
                        self._save_data()

                    return result, msg
        except Exception: return True, "Check Error"

# --- 4. MICROSTRUCTURE ---
class MarketMicrostructure:
    def __init__(self, exchange):
        self.exchange = exchange
    
    async def check_depth_and_spread(self, symbol):
        if not config.CHECK_SPREAD and not config.CHECK_ORDERBOOK:
            return 2.0, 100000, 0.01 

        try:
            ob = await self.exchange.fetch_order_book(symbol, limit=config.ORDERBOOK_DEPTH)
            if not ob['bids'] or not ob['asks']: return 0, 0, 999 
            best_bid = ob['bids'][0][0]
            best_ask = ob['asks'][0][0]
            spread_pct = ((best_ask - best_bid) / best_ask) * 100
            bids_vol = sum([x[1] for x in ob['bids']])
            asks_vol = sum([x[1] for x in ob['asks']])
            ratio = bids_vol / asks_vol if asks_vol > 0 else 0
            return ratio, bids_vol, spread_pct
        except Exception: return 0, 0, 999

# --- 5. RISK ---
class RiskManager:
    @staticmethod
    def check_scam_protection(percentage, spread):
        if config.CHECK_PUMP and percentage > config.MAX_PUMP_PERCENT: 
            return False, f"Pumped (+{percentage}%)"
        if config.CHECK_SPREAD and spread > config.MAX_SPREAD_PERCENT: 
            return False, f"Spread ({spread:.2f}%)"
        return True, "OK"

    @staticmethod
    def calculate_trade_plan(price, atr):
        stop_loss = price - (atr * config.ATR_MULTIPLIER)
        take_profit = price + (atr * config.ATR_MULTIPLIER * 1.5) 
        risk_pct = ((price - stop_loss) / price) * 100
        return {'stop_loss': stop_loss, 'take_profit': take_profit, 'risk_pct': risk_pct}

# --- 6. EXECUTION ---
class ExecutionEngine:
    def __init__(self, exchange, notifier, storage):
        self.exchange = exchange
        self.notifier = notifier
        self.storage = storage
        self.paper_positions = {} 
        self.chart_base = "https://www.bybit.com/trade/usdt/"
        self.paper_balance = config.PAPER_START_BALANCE
        self.locked_margin = 0.0  # сколько забронировано под открытые бумажные позиции

    def build_chart_link(self, symbol):
        base = symbol.split('/')[0].replace('.', '')
        return f"{self.chart_base}{base.lower()}usdt"

    def _calc_equity(self):
        return self.paper_balance + self.locked_margin

    def _realize_partial(self, pos, current_price, fraction):
        if fraction <= 0 or fraction >= 1: 
            return 0.0
        stake = pos.get('stake', 0)
        qty = pos.get('qty', 0)
        if stake <= 0 or qty <= 0:
            return 0.0
        partial_stake = stake * fraction
        partial_qty = qty * fraction
        exit_fill = current_price * (1 - config.SLIPPAGE_PCT / 100)
        exit_value = partial_qty * exit_fill
        fee_rate = getattr(config, "TRADING_FEE_RATE", getattr(config, "TAKER_FEE_RATE", 0.0))
        fee_open = partial_stake * fee_rate
        fee_close = exit_value * fee_rate
        pnl_amount = exit_value - partial_stake - fee_open - fee_close

        # обновить балансы и позицию
        self.locked_margin = max(0.0, self.locked_margin - partial_stake)
        self.paper_balance += partial_stake + pnl_amount
        pos['stake'] = stake - partial_stake
        pos['qty'] = qty - partial_qty
        # риск на остаток (не ниже 0)
        risk_fraction = max(0.0, (pos['entry'] - pos['sl']) / pos['entry']) if pos.get('entry') else 0.0
        pos['risk_amount'] = pos['stake'] * risk_fraction
        return pnl_amount

    async def execute_trade(self, symbol, plan, current_price):
        # бумагa
        if config.PAPER_TRADING:
            if len(self.paper_positions) >= config.MAX_OPEN_POSITIONS:
                if config.CONSOLE_LOG: print(f"{Fore.YELLOW}⚠️ Max Paper positions reached{Style.RESET_ALL}")
                return False
            equity = self._calc_equity()
            free_cash = self.paper_balance
            if equity <= 0 or free_cash <= 0:
                if config.CONSOLE_LOG: print(f"{Fore.YELLOW}⚠️ Баланс исчерпан{Style.RESET_ALL}")
                return False
            risk_fraction = (current_price - plan['stop_loss']) / current_price
            if risk_fraction <= 0:
                if config.CONSOLE_LOG: print(f"{Fore.YELLOW}⚠️ Невалидный SL (ниже/равно входу){Style.RESET_ALL}")
                return False
            target_risk_value = equity * config.RISK_PER_TRADE_PCT
            position_cap = equity * config.POSITION_SIZE_PCT
            stake_by_risk = target_risk_value / risk_fraction
            stake = min(position_cap, stake_by_risk, free_cash)
            if stake <= 0:
                if config.CONSOLE_LOG: print(f"{Fore.YELLOW}⚠️ Ставка получилась нулевой{Style.RESET_ALL}")
                return False

            # лимит суммарного риска
            total_risk_open = sum(p.get('risk_amount', 0) for p in self.paper_positions.values())
            risk_amount_new = stake * risk_fraction
            if (total_risk_open + risk_amount_new) > (equity * config.MAX_TOTAL_RISK_PCT):
                if config.CONSOLE_LOG: print(f"{Fore.YELLOW}⚠️ Превышен лимит общего риска{Style.RESET_ALL}")
                return False
            
            # списываем баланс и блокируем под позицию, как при реальной покупке/марже
            self.paper_balance -= stake
            self.locked_margin += stake
            # симулируем проскальзывание и фактическую цену входа
            fill_entry = current_price * (1 + config.SLIPPAGE_PCT / 100)
            qty = stake / fill_entry
            self.paper_positions[symbol] = {
                'entry': fill_entry,
                'tp': plan['take_profit'],
                'sl': plan['stop_loss'],
                'start_time': time.time(),
                'symbol': symbol,
                'peak': current_price,  # для трейлинга (по рыночной цене)
                'stake': stake,
                'risk_amount': risk_amount_new,
                'fill_entry': fill_entry,
                'qty': qty,
                'tp1_taken': False
            }
            
            if config.CONSOLE_LOG:
                print(f"{Fore.MAGENTA}📝 Бумажная покупка: {symbol} @ {current_price} (stake ${stake:.2f}){Style.RESET_ALL}")

            self.storage.log_trade_open(
                symbol=symbol,
                side="buy",
                entry=current_price,
                sl=plan['stop_loss'],
                tp=plan['take_profit'],
                mode="paper",
                reason="signal_accepted"
            )
            
            pair_label = symbol.split(':')[0]
            chart_link = self.build_chart_link(symbol)
            msg = (
                f"📝 <b>Открыт paper-сделка: {pair_label}</b>\n"
                f"🔹 Вход: {current_price}\n"
                f"🛡 SL: {plan['stop_loss']:.4f}\n"
                f"🎯 TP: {plan['take_profit']:.4f}\n"
                f"📈 График: {chart_link}\n"
                f"<i>Данные рынка реальные, деньги виртуальные.</i>"
            )
            await self.notifier.send_alert(msg)
            return True
        else:
            # реал: проверяем баланс USDT
            try:
                bal = await self.exchange.fetch_balance()
                free_usdt = bal.get('USDT', {}).get('free', 0)
                if free_usdt < config.DEPOSIT_PER_TRADE:
                    if config.CONSOLE_LOG: print(f"{Fore.YELLOW}⚠️ Недостаточно USDT для сделки (free {free_usdt}){Style.RESET_ALL}")
                    return False
            except Exception as e:
                if config.CONSOLE_LOG: print(f"{Fore.YELLOW}⚠️ Не удалось получить баланс: {e}{Style.RESET_ALL}")
                return False
            # Реальная торговля пока не реализована
            if config.CONSOLE_LOG:
                print(f"{Fore.YELLOW}⚠️ Реальная торговля не активна в коде (stub){Style.RESET_ALL}")
            return False

    async def _finalize_position(self, symbol, current_price, result, reason_tag):
        pos = self.paper_positions.get(symbol)
        if not pos: return

        stake = pos.get('stake', 0)
        fill_entry = pos.get('fill_entry', pos['entry'])
        qty = pos.get('qty', stake / fill_entry if fill_entry else 0)
        exit_fill = current_price * (1 - config.SLIPPAGE_PCT / 100)
        exit_value = qty * exit_fill
        fee_rate = getattr(config, "TRADING_FEE_RATE", getattr(config, "TAKER_FEE_RATE", 0.0))
        fee_open = stake * fee_rate
        fee_close = exit_value * fee_rate
        pnl_amount = exit_value - stake - fee_open - fee_close
        pnl_percent = (pnl_amount / stake * 100) if stake else 0.0
        # вернуть залог (освободить) + вернуть его в баланс, учесть PnL отдельно
        self.locked_margin = max(0.0, self.locked_margin - stake)
        self.paper_balance += stake + pnl_amount
        duration = int(time.time() - pos['start_time'])

        if config.CONSOLE_LOG:
            color = Fore.GREEN if "WIN" in result else Fore.RED
            print(f"\n{color}{result} {symbol}: {pnl_percent:.2f}% ({duration}s) | Баланс: {self.paper_balance:.2f}{Style.RESET_ALL}")

        msg = (
            f"<b>{result} CLOSED: {symbol.split(':')[0]}</b>\n"
            f"💵 PnL: <b>{pnl_percent:.2f}%</b>\n"
            f"💰 Баланс: {self.paper_balance:.2f}\n"
            f"⏱ Duration: {duration}s\n"
            f"🚪 Exit: {current_price}"
        )
        await self.notifier.send_alert(msg)

        self.storage.log_trade_close(
            symbol=symbol,
            entry=pos['entry'],
            exit_price=current_price,
            pnl_pct=pnl_percent,
            result=result,
            duration_sec=duration,
            mode="paper",
            reason=reason_tag
        )

        del self.paper_positions[symbol]

    async def monitor_paper_positions(self, tickers):
        if not self.paper_positions: return

        for symbol in list(self.paper_positions.keys()):
            if symbol not in tickers: continue
            
            pos = self.paper_positions[symbol]
            current_price = tickers[symbol]['last']
            entry_price = pos.get('entry', current_price)
            pnl_pct_live = ((current_price - entry_price) / entry_price) * 100 if entry_price else 0.0
            now = time.time()

            # трейлинг: обновляем пик и подтягиваем SL вверх, если достигнут порог профита
            if config.TRAIL_AFTER_PCT > 0:
                pos['peak'] = max(pos.get('peak', pos['entry']), current_price)
                peak_profit = ((pos['peak'] - pos['entry']) / pos['entry']) * 100
                if peak_profit >= config.TRAIL_AFTER_PCT:
                    trail_stop = pos['peak'] * (1 - config.TRAIL_OFFSET_PCT / 100)
                    if trail_stop > pos['sl']:
                        pos['sl'] = trail_stop

            # безубыток
            if config.BREAKEVEN_AFTER_PCT > 0 and pnl_pct_live >= config.BREAKEVEN_AFTER_PCT and pos['sl'] < pos['entry']:
                pos['sl'] = pos['entry']

            # частичная фиксация
            if config.PARTIAL_TP_PCT > 0 and (not pos.get('tp1_taken')) and pnl_pct_live >= config.PARTIAL_TP_PCT:
                pnl_realized = self._realize_partial(pos, current_price, config.PARTIAL_TP_SIZE)
                pos['tp1_taken'] = True
                if config.CONSOLE_LOG:
                    print(f"{Fore.CYAN}ℹ️ Частичный выход {symbol}: +${pnl_realized:.2f}, остаток ${pos.get('stake',0):.2f}{Style.RESET_ALL}")

            if current_price >= pos['tp']:
                await self._finalize_position(symbol, pos['tp'], "✅ WIN (TP)", "tp")
            elif current_price <= pos['sl']:
                await self._finalize_position(symbol, pos['sl'], "❌ LOSS (SL)", "sl")
            else:
                # тайм-аут
                if config.TIMEOUT_MINUTES > 0:
                    ttl = config.TIMEOUT_MINUTES * 60
                    if (now - pos['start_time']) >= ttl:
                        await self._finalize_position(symbol, current_price, "⚠️ TIMEOUT CLOSE", "timeout")

    async def force_close_all(self, tickers, reason="manual_close_all"):
        for symbol in list(self.paper_positions.keys()):
            price = tickers.get(symbol, {}).get('last')
            if price:
                await self._finalize_position(symbol, price, "⚠️ CLOSED MANUAL", reason)

    async def force_close_symbol(self, symbol, tickers, reason="manual_close"):
        if symbol not in self.paper_positions: return False
        price = tickers.get(symbol, {}).get('last')
        if not price: return False
        await self._finalize_position(symbol, price, "⚠️ CLOSED MANUAL", reason)
        return True

# --- 7. MAIN BOT ---
class TradingBot:
    def __init__(self):
        if not config.BYBIT_API_KEY:
            print(f"{Fore.RED}❌ ERROR: Ключи Mainnet не найдены!{Style.RESET_ALL}")
            exit()
        self.exchange = ccxt.bybit({
            'apiKey': config.BYBIT_API_KEY, 
            'secret': config.BYBIT_SECRET,
            'enableRateLimit': True, 
            'options': {'defaultType': 'swap'}
        })
        
        if config.TESTNET_MODE:
            self.exchange.set_sandbox_mode(True) 
        
        self.previous_volumes = {}
        self.previous_prices = {}
        self.dynamic_blacklist = {} 
        self.last_alert_time = {}
        self.notifier = TelegramNotifier()
        self.tg_controller = TelegramController(self)
        self.microstructure = MarketMicrostructure(self.exchange)
        if getattr(config, "USE_POSTGRES", False):
            try:
                self.storage = PGStorage(config)
                if config.CONSOLE_LOG:
                    print(f"{Fore.GREEN}ℹ️ Используется PostgreSQL storage{Style.RESET_ALL}")
            except Exception as e:
                print(f"{Fore.RED}❌ Не удалось подключиться к Postgres: {e}{Style.RESET_ALL}")
                exit(1)
        else:
            self.storage = Storage(config.DB_FILE)
        if getattr(config, "RESET_STATS_ON_START", False):
            self.storage.reset_stats()
            if config.CONSOLE_LOG:
                print(f"{Fore.YELLOW}ℹ️ Статистика сигналов/сделок обнулена при старте{Style.RESET_ALL}")
        self.executor = ExecutionEngine(self.exchange, self.notifier, self.storage)
        self.supply_monitor = SupplyMonitor()
        self.paused = False
        self._last_pause_log = 0

    async def check_global_trend(self, symbol):
        if not config.CHECK_TREND: return True, 0
        try:
            candles_1h = await self.exchange.fetch_ohlcv(symbol, timeframe=config.TREND_TIMEFRAME, limit=300)
            if not candles_1h: return False, 0
            df_1h = pd.DataFrame(candles_1h, columns=['time', 'open', 'high', 'low', 'close', 'volume'])
            ema_200 = ManualTA.calculate_ema(df_1h['close'], span=config.EMA_PERIOD).iloc[-1]
            return (df_1h['close'].iloc[-1] > ema_200), ema_200
        except Exception: return True, 0 

    async def analyze_full_context(self, symbol, percentage):
        if symbol in self.dynamic_blacklist:
            if time.time() < self.dynamic_blacklist[symbol]: return None, "In Penalty Box"
            else: del self.dynamic_blacklist[symbol]

        ob_ratio, bids_vol, spread = await self.microstructure.check_depth_and_spread(symbol)
        is_safe, reason = RiskManager.check_scam_protection(percentage, spread)
        if not is_safe: return None, reason

        if config.CHECK_ORDERBOOK and ob_ratio < config.IMBALANCE_THRESHOLD:
            return None, f"OB Bearish ({ob_ratio:.2f})"

        is_trend_ok, ema_val = await self.check_global_trend(symbol)
        if not is_trend_ok: return None, f"Below EMA200"

        candles = await self.exchange.fetch_ohlcv(symbol, timeframe=config.TIMEFRAME, limit=config.LOOKBACK_CANDLES)
        if not candles: return None, "No Data"
        df = pd.DataFrame(candles, columns=['time', 'open', 'high', 'low', 'close', 'volume'])
        
        rsi = ManualTA.calculate_rsi(df['close']).iloc[-1]
        atr = ManualTA.calculate_atr(df).iloc[-1]
        price = df['close'].iloc[-1]
        
        if config.CHECK_RSI and rsi > config.RSI_LIMIT: return None, f"RSI Overheated"

        is_supply_safe, supply_msg = await self.supply_monitor.check_inflation(symbol)
        if not is_supply_safe: return None, supply_msg

        return {
            'price': price, 'rsi': rsi, 'atr': atr,
            'ob_ratio': ob_ratio, 'spread': spread,
            'plan': RiskManager.calculate_trade_plan(price, atr)
        }, "OK"

    async def detect_anomalies(self, tickers):
        current_ts = time.time()
        
        # --- ДАШБОРД ---
        valid_coins = sum(1 for v in tickers.values() if v['quoteVolume'] > config.MIN_24H_VOLUME)
        btc_price = tickers.get('BTC/USDT:USDT', {}).get('last', 0)
        
        if not config.CONSOLE_LOG:
            time_now = datetime.now().strftime("%H:%M:%S")
            print(f"\r[{time_now}] 🔍 Scan: {len(tickers)} pairs | Valid: {valid_coins}...", end="")
        else:
            time_now = datetime.now().strftime("%H:%M:%S")
            header = (
                f"\n--- ⏳ ЦИКЛ {time_now} --- "
                f"BTC: ${btc_price:,.0f} | Проходит объемный фильтр: {valid_coins} | Открытых бумаг: {len(self.executor.paper_positions)}"
            )
            print(f"{Fore.LIGHTBLACK_EX}{header}{Style.RESET_ALL}")

        for symbol, data in tickers.items():
            current_vol = data['quoteVolume']
            current_price = data['last']
            percentage = data.get('percentage', 0)
            
            if symbol not in self.previous_volumes:
                self.previous_volumes[symbol] = current_vol
                self.previous_prices[symbol] = current_price
                continue

            vol_delta = current_vol - self.previous_volumes[symbol]
            
            prev_price = self.previous_prices[symbol]
            price_delta_percent = 0
            if prev_price > 0:
                price_delta_percent = ((current_price - prev_price) / prev_price) * 100

            # --- ТРИГГЕРЫ (ДЛЯ СИГНАЛА) ---
            # Для сигнала нам по-прежнему нужен ПРИТОК (vol_delta > 0) или Скачок цены
            is_volume_spike = (vol_delta > config.SPIKE_THRESHOLD_USDT)
            target_price_jump = getattr(config, 'PRICE_JUMP_PERCENT', 0.2)
            is_price_spike = (price_delta_percent > target_price_jump)

            # --- ВИЗУАЛИЗАЦИЯ (ДЛЯ ГЛАЗ) ---
            if config.CONSOLE_LOG:
                # Показываем активность, если модуль изменения объема значительный
                # ИЛИ если цена дернулась (даже чуть-чуть)
                # abs(vol_delta) позволяет видеть и ОТТОК денег (красный шум)
                if (abs(vol_delta) > (config.SPIKE_THRESHOLD_USDT * 0.1)) or (abs(price_delta_percent) > 0.05):
                    
                    # Если это НЕ полноценный сигнал, выводим как шум
                    if not ((is_volume_spike or is_price_spike) and percentage > 0):
                        if vol_delta < 0:
                            # Отток денег (уходит объем)
                            print(f"{Fore.LIGHTBLACK_EX}   Отток:   {symbol:<10} | Объем: -${abs(vol_delta):,.0f} | Изм. цены: {percentage:.2f}%{Style.RESET_ALL}")
                        else:
                            # Приток, но слабый (или цена падает)
                            color = Fore.RED if percentage < 0 else Fore.BLACK + Style.BRIGHT
                            print(f"{color}   Шум:     {symbol:<10} | Объем: +${vol_delta:,.0f} | Прыжок: {price_delta_percent:.2f}% | Изм. цены: {percentage:.2f}%{Style.RESET_ALL}")

            # --- ОБРАБОТКА СИГНАЛА ---
            if (is_volume_spike or is_price_spike) and percentage > 0:
                last_alert = self.last_alert_time.get(symbol, 0)
                cooldown_seconds = getattr(config, "COOLDOWN_SECONDS", getattr(config, "COOLDOWN_MINUTES", 0) * 60)
                if current_ts - last_alert > cooldown_seconds:
                    if config.CONSOLE_LOG:
                        trigger_msg = "VOL" if is_volume_spike else "PRICE"
                        if is_volume_spike and is_price_spike: trigger_msg = "COMBO"
                        print(f"{Fore.CYAN}⚡ Триггер ({trigger_msg}): {symbol:<10} | Прирост объема: ${vol_delta:,.0f} | Прыжок цены: {price_delta_percent:.2f}%{Style.RESET_ALL}")
                    
                    context, reason = await self.analyze_full_context(symbol, percentage)
                    
                    if context:
                        if config.CONSOLE_LOG: print(f"{Fore.GREEN}   >>> ✅ Сигнал принят, готовим сделку{Style.RESET_ALL}")
                        self.storage.log_signal(
                            symbol=symbol,
                            trigger=trigger_msg,
                            price=context['price'],
                            rsi=context['rsi'],
                            ob_ratio=context['ob_ratio'],
                            spread=context['spread'],
                            vol_delta=vol_delta,
                            price_jump=price_delta_percent,
                            decision="accepted",
                            reason="ok"
                        )
                        success = await self.executor.execute_trade(symbol, context['plan'], context['price'])
                        if success:
                            self.dynamic_blacklist[symbol] = time.time() + (config.COOLDOWN_MINUTES * 60)
                            self.last_alert_time[symbol] = current_ts
                    else:
                        # spread здесь не всегда доступен (если отказ до расчёта стакана), логируем как 0
                        self.storage.log_signal(
                            symbol=symbol,
                            trigger=trigger_msg,
                            price=current_price,
                            rsi=0,
                            ob_ratio=0,
                            spread=0,
                            vol_delta=vol_delta,
                            price_jump=price_delta_percent,
                            decision="rejected",
                            reason=reason
                        )
                        if config.CONSOLE_LOG and "Penalty" not in reason:
                            print(f"{Fore.YELLOW}   >>> 🚫 Отказ по фильтрам: {reason}{Style.RESET_ALL}")

            self.previous_volumes[symbol] = current_vol
            self.previous_prices[symbol] = current_price

    async def run(self):
        print(f"\n{Fore.GREEN}🚀 Beast Bot v16.0 (Fix: Rolling Window Logic) Started...{Style.RESET_ALL}")
        await self.notifier.send_alert(f"🤖 <b>Bot v16.0</b>\nLogic: Fixed.")
        self._tg_task = asyncio.create_task(self.tg_controller.run())
        
        while True:
            try:
                tickers = await self.exchange.fetch_tickers()
                await self.executor.monitor_paper_positions(tickers)
                if self.paused:
                    now = time.time()
                    if config.CONSOLE_LOG and (now - self._last_pause_log) > 10:
                        print(f"{Fore.YELLOW}⏸ Пауза: анализ рынка остановлен (ожидаю команду /start){Style.RESET_ALL}")
                        self._last_pause_log = now
                else:
                    await self.detect_anomalies(tickers) # targets фильтруются внутри
                # heartbeat для healthcheck
                self.storage.heartbeat()
            except Exception as e:
                if config.CONSOLE_LOG:
                    print(f"{Fore.RED}⚠️ Ошибка цикла: {e}{Style.RESET_ALL}")
                self.storage.log_event("error", "main_loop", {"error": str(e)})
            await asyncio.sleep(config.POLL_INTERVAL)

    async def close(self):
        if hasattr(self, "_tg_task"):
            self._tg_task.cancel()
        await self.exchange.close()

    def pause(self):
        self.paused = True

    def resume(self):
        self.paused = False

if __name__ == "__main__":
    bot = TradingBot()
    try:
        asyncio.run(bot.run())
    except KeyboardInterrupt:
        pass
    finally:
        asyncio.run(bot.close())
