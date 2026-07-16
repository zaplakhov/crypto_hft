"""
Main Event Loop - главный движок бота с поддержкой REST и WebSocket режимов.
"""

import asyncio
import time
from datetime import datetime, timezone

import ccxt.async_support as ccxt
from colorama import Fore, Style

import config
from core.execution import ExecutionEngine
from core.logger import print
from strategies.signals import SignalProcessor
from telegram.bot_service import TelegramController, TelegramNotifier


class TradingEngine:
    """
    Главный движок торгового бота.
    Поддерживает REST (v16) и WebSocket (v17) режимы.
    """

    def __init__(self, storage):
        """
        Инициализация движка.

        Args:
            storage: Storage или PGStorage экземпляр
        """
        if not config.BYBIT_API_KEY:
            print(f"{Fore.RED}❌ ERROR: Ключи Mainnet не найдены!{Style.RESET_ALL}")
            exit()

        self.exchange = ccxt.bybit(
            {
                "apiKey": config.BYBIT_API_KEY,
                "secret": config.BYBIT_SECRET,
                "enableRateLimit": True,
                "options": {"defaultType": "swap"},
            }
        )

        if config.TESTNET_MODE:
            self.exchange.set_sandbox_mode(True)

        self.storage = storage
        self.notifier = TelegramNotifier()
        self.executor = ExecutionEngine(self.exchange, self.notifier, self.storage)
        self.tg_controller = TelegramController(self)

        # WebSocket компоненты (инициализируются при необходимости)
        self.websocket_client = None
        self.sliding_window = None
        self.orderbook_manager = None
        self.volume_spike_detector = None
        self.signal_processor = None

        # REST режим компоненты
        self.previous_volumes = {}
        self.previous_prices = {}
        self.dynamic_blacklist = {}
        self.last_alert_time = {}
        self.previous_obi = {}  # Предыдущие значения OBI по символам для отслеживания улучшения

        # Состояние
        self.paused = False
        self._last_pause_log = 0
        self.current_tickers = {}  # Кеш тикеров для Telegram команд

        # Использовать WebSocket или REST
        self.use_websocket = getattr(config, "USE_WEBSOCKET", False)

        # Время старта сессии (UTC ISO) — статистика в Telegram считается только
        # по сделкам/сигналам этой сессии, чтобы после рестарта был "чистый лист".
        self.session_start = datetime.now(timezone.utc).isoformat()

        # Strategy Router (инициализируется после WebSocket компонентов)
        self.strategy_router = None

    def resume(self):
        """Возобновить работу."""
        self.paused = False

    def pause(self):
        """Приостановить работу."""
        self.paused = True

    async def _init_websocket_mode(self):
        """Инициализация WebSocket режима."""
        # Lazy import WebSocket модулей
        try:
            from data.feed import BybitWebsocketClient
            from data.orderbook import OrderBookManager
            from data.sliding_window import MultiSymbolSlidingWindow
            from strategies.volume_spike import VolumeSpikeDetector
        except ImportError as e:
            print(f"{Fore.RED}❌ Не удалось импортировать WebSocket модули: {e}{Style.RESET_ALL}")
            print(f"{Fore.YELLOW}💡 Установите зависимости: pip install websockets{Style.RESET_ALL}")
            raise

        # Определяем начальный список символов
        # Если авторанжирование включено, начальная подписка будет сделана в _auto_rank_loop
        # Поэтому используем минимальный список для быстрого старта
        if getattr(config, "AUTO_RANK_SYMBOLS", False):
            # При авторанжировании используем минимальный список для быстрого старта
            # Реальный список будет получен в _auto_rank_loop
            initial_symbols = getattr(config, "WEBSOCKET_SYMBOLS", ["BTC/USDT:USDT", "ETH/USDT:USDT"])
        else:
            initial_symbols = getattr(config, "WEBSOCKET_SYMBOLS", ["BTC/USDT:USDT", "ETH/USDT:USDT"])

        # Инициализация компонентов
        self.sliding_window = MultiSymbolSlidingWindow()
        self.orderbook_manager = OrderBookManager()
        self.volume_spike_detector = VolumeSpikeDetector(self.sliding_window)
        self.signal_processor = SignalProcessor(self.exchange, self.orderbook_manager)

        # Для авторанжирования: счетчик всплесков по символам
        self.symbol_spike_count = {}  # {symbol: count} - количество всплесков за период

        # Инициализация Strategy Router
        from strategies.mean_reversion import MeanReversionStrategy
        from strategies.micro_trend import MicroTrendStrategy
        from strategies.range_trading import RangeTradingStrategy
        from strategies.spike_strategy import SpikeStrategy
        from strategies.strategy_router import StrategyRouter

        self.strategy_router = StrategyRouter()
        # Range Trading - первая стратегия (по умолчанию)
        range_strategy = RangeTradingStrategy(self.exchange, self.signal_processor)
        self.strategy_router.register_strategy(range_strategy)
        if config.CONSOLE_LOG:
            print(f"{Fore.GREEN}✅ Зарегистрирована стратегия: 📊 Range Trading{Style.RESET_ALL}")

        spike_strategy = SpikeStrategy(self.volume_spike_detector, self.signal_processor, self.orderbook_manager)
        self.strategy_router.register_strategy(spike_strategy)
        if config.CONSOLE_LOG:
            print(f"{Fore.GREEN}✅ Зарегистрирована стратегия: ⚡ Spike{Style.RESET_ALL}")

        mean_reversion_strategy = MeanReversionStrategy(self.exchange, self.signal_processor)
        self.strategy_router.register_strategy(mean_reversion_strategy)
        if config.CONSOLE_LOG:
            print(f"{Fore.GREEN}✅ Зарегистрирована стратегия: 🔄 Mean Reversion{Style.RESET_ALL}")

        micro_trend_strategy = MicroTrendStrategy(self.exchange, self.signal_processor, self.sliding_window)
        self.strategy_router.register_strategy(micro_trend_strategy)
        if config.CONSOLE_LOG:
            print(f"{Fore.GREEN}✅ Зарегистрирована стратегия: 📈 Micro-Trend{Style.RESET_ALL}")

        # Логируем активную стратегию при старте
        active_strategy_name = self.strategy_router.get_active_strategy_name()
        strategy_display = {
            "spike": "⚡ Spike",
            "mean_reversion": "🔄 Mean Reversion",
            "micro_trend": "📈 Micro-Trend",
            "range_trading": "📊 Range Trading",
        }.get(active_strategy_name, active_strategy_name)
        if config.CONSOLE_LOG:
            print(f"{Fore.MAGENTA}⚙️ Активная стратегия при старте: {strategy_display}{Style.RESET_ALL}")

        # Callbacks для WebSocket
        async def handle_trade(data):
            """Обработка сделок из WebSocket."""
            try:
                topic = data.get("topic", "")
                # Извлечь символ из topic (например, "publicTrade.BTCUSDT" -> "BTC/USDT:USDT")
                symbol_part = topic.split(".")[-1]
                symbol = f"{symbol_part[:-4]}/USDT:USDT" if symbol_part.endswith("USDT") else symbol_part

                # Проверяем, что символ в активных подписках
                if hasattr(self, "websocket_client") and self.websocket_client:
                    active_symbols = set(getattr(self.websocket_client, "symbols", []))
                    if symbol not in active_symbols:
                        # Игнорируем сделки для символов, от которых отписались
                        return

                trades = data.get("data", [])
                for trade in trades:
                    volume = float(trade.get("v", 0))  # объем в базовой валюте
                    price = float(trade.get("p", 0))
                    timestamp = float(trade.get("T", time.time() * 1000)) / 1000  # мс -> сек

                    # Добавить в sliding window
                    self.sliding_window.add_trade(symbol, volume * price, price, timestamp)

                    # Обновить детектор объема
                    self.volume_spike_detector.update(symbol, timestamp)
            except Exception as e:
                if config.CONSOLE_LOG:
                    print(f"{Fore.YELLOW}⚠️ Ошибка обработки trade: {e}{Style.RESET_ALL}")

        async def handle_orderbook(data):
            """Обработка стакана из WebSocket."""
            try:
                topic = data.get("topic", "")
                symbol_part = topic.split(".")[-1]
                symbol = f"{symbol_part[:-4]}/USDT:USDT" if symbol_part.endswith("USDT") else symbol_part

                orderbook_data = data.get("data", {})
                if "s" in orderbook_data:  # snapshot
                    bids = orderbook_data.get("b", [])
                    asks = orderbook_data.get("a", [])
                    self.orderbook_manager.update_snapshot(symbol, bids, asks)
                elif "b" in orderbook_data or "a" in orderbook_data:  # delta
                    bids = orderbook_data.get("b", [])
                    asks = orderbook_data.get("a", [])
                    self.orderbook_manager.update_delta(symbol, bids, asks)
            except Exception as e:
                if config.CONSOLE_LOG:
                    print(f"{Fore.YELLOW}⚠️ Ошибка обработки orderbook: {e}{Style.RESET_ALL}")

        callbacks = {"publicTrade": handle_trade, "orderbook": handle_orderbook}

        self.websocket_client = BybitWebsocketClient(initial_symbols, callbacks)

    async def _websocket_strategy_loop(self):
        """Цикл анализа стратегии в WebSocket режиме."""
        last_dashboard_time = 0
        dashboard_interval = 2.0  # Вывод дашборда каждые 2 секунды

        while True:
            try:
                if self.paused:
                    now = time.time()
                    if config.CONSOLE_LOG and (now - self._last_pause_log) > 10:
                        print(f"{Fore.YELLOW}⏸ Пауза: анализ рынка остановлен{Style.RESET_ALL}")
                        self._last_pause_log = now
                    await asyncio.sleep(1)
                    continue

                current_time = time.time()

                # Периодический вывод дашборда
                if current_time - last_dashboard_time >= dashboard_interval:
                    last_dashboard_time = current_time

                    # Получить статистику
                    all_volumes = self.sliding_window.get_all_volumes(current_time)
                    active_symbols = len(all_volumes)

                    # Получить метрики WebSocket
                    ws_latency = self.websocket_client.last_latency_ms
                    latency_str = f"{ws_latency:.0f}ms" if ws_latency else "N/A"

                    # Получить статистику позиций
                    open_positions = (
                        len(self.executor.paper_positions) if hasattr(self.executor, "paper_positions") else 0
                    )

                    # Получить топ Z-Score
                    top_zscore = 0.0
                    top_symbol = ""
                    for symbol in all_volumes.keys():
                        zscore = self.volume_spike_detector.get_zscore(symbol)
                        if zscore is not None and zscore > top_zscore:
                            top_zscore = zscore
                            top_symbol = symbol

                    # Вывод дашборда
                    if not config.CONSOLE_LOG:
                        time_now = datetime.now().strftime("%H:%M:%S")
                        symbol_display = top_symbol[:8] if top_symbol else "N/A"
                        print(
                            f"\r[{time_now}] 🔍 WS: {active_symbols} symbols | Latency: {latency_str} | Positions: {open_positions} | Top Z: {top_zscore:.2f} ({symbol_display})",
                            end="",
                        )
                    else:
                        time_now = datetime.now().strftime("%H:%M:%S")
                        # Получаем активную стратегию для дашборда
                        active_strategy_name_dash = (
                            self.strategy_router.get_active_strategy_name() if self.strategy_router else "spike"
                        )
                        strategy_display_dash = {
                            "spike": "⚡ Spike",
                            "mean_reversion": "🔄 MR",
                            "micro_trend": "📈 MT",
                            "range_trading": "📊 RT",
                        }.get(active_strategy_name_dash, active_strategy_name_dash)

                        header = (
                            f"[{time_now}] 📡 WebSocket Dashboard | "
                            f"Strategy: {strategy_display_dash} | "
                            f"Symbols: {active_symbols} | "
                            f"Latency: {latency_str} | "
                            f"Positions: {open_positions}"
                        )
                        if top_zscore > 0:
                            header += f" | Top Z-Score: {top_zscore:.2f} ({top_symbol})"
                        print(f"{Fore.LIGHTBLACK_EX}{header}{Style.RESET_ALL}")

                # Проверка всех символов на всплески объема
                all_volumes = self.sliding_window.get_all_volumes(current_time)

                # Периодическая очистка неактивных символов (каждые 5 минут)
                if hasattr(self, "websocket_client") and self.websocket_client and (int(current_time) % 300 == 0):
                    active_symbols = set(getattr(self.websocket_client, "symbols", []))
                    if hasattr(self, "sliding_window") and self.sliding_window:
                        removed_count = self.sliding_window.remove_symbols_not_in_list(active_symbols)
                        if removed_count > 0 and config.CONSOLE_LOG:
                            print(
                                f"{Fore.YELLOW}🧹 Периодическая очистка: удалено {removed_count} символов из sliding_window{Style.RESET_ALL}"
                            )
                    if hasattr(self, "volume_spike_detector") and self.volume_spike_detector:
                        removed_count = self.volume_spike_detector.remove_symbols_not_in_list(active_symbols)
                        if removed_count > 0 and config.CONSOLE_LOG:
                            print(
                                f"{Fore.YELLOW}🧹 Периодическая очистка: удалено {removed_count} символов из volume_spike_detector{Style.RESET_ALL}"
                            )
                    # Обновляем all_volumes после очистки
                    all_volumes = self.sliding_window.get_all_volumes(current_time)

                # Фильтруем по активным подпискам
                if hasattr(self, "websocket_client") and self.websocket_client:
                    active_symbols = set(getattr(self.websocket_client, "symbols", []))
                    all_volumes = {sym: vol for sym, vol in all_volumes.items() if sym in active_symbols}

                # Получаем активную стратегию
                active_strategy = self.strategy_router.get_active_strategy() if self.strategy_router else None
                active_strategy_name = (
                    self.strategy_router.get_active_strategy_name() if self.strategy_router else "spike"
                )

                # Логируем активную стратегию в начале цикла (периодически)
                if config.CONSOLE_LOG and (int(current_time) % 60 == 0):  # Раз в минуту
                    strategy_display = {
                        "spike": "⚡ Spike",
                        "mean_reversion": "🔄 Mean Reversion",
                        "micro_trend": "📈 Micro-Trend",
                        "range_trading": "📊 Range Trading",
                    }.get(active_strategy_name, active_strategy_name)
                    print(
                        f"{Fore.MAGENTA}⚙️ Активная стратегия: {strategy_display} | Символов в мониторинге: {len(all_volumes)}{Style.RESET_ALL}"
                    )

                for symbol, volume in all_volumes.items():
                    # Проверка игнор-листа (применяется ко всем стратегиям)
                    ignore_list = getattr(config, "IGNORE_LIST", [])
                    if symbol in ignore_list:
                        continue

                    # Обновить детектор
                    self.volume_spike_detector.update(symbol, current_time)

                    # Проверить на всплеск
                    is_spike = self.volume_spike_detector.is_spike(symbol)

                    # Если активна не spike стратегия, используем роутер
                    if active_strategy_name != "spike" and active_strategy:
                        # Получаем режим рынка
                        market_regime_data = None
                        if self.signal_processor and self.signal_processor.regime_detector:
                            try:
                                market_regime_data = await self.signal_processor.regime_detector.detect_regime(
                                    symbol, self.exchange, timeframes=["1h", "4h"]
                                )
                            except Exception as e:
                                if config.CONSOLE_LOG:
                                    print(
                                        f"{Fore.YELLOW}⚠️ Ошибка определения режима рынка для {symbol}: {e}{Style.RESET_ALL}"
                                    )
                                pass

                        # Получаем текущую цену
                        ob = self.orderbook_manager.get_or_create(symbol)
                        current_price = ob.get_best_bid() or ob.get_best_ask()
                        if not current_price:
                            try:
                                ticker = await self.exchange.fetch_ticker(symbol)
                                current_price = ticker["last"]
                            except Exception:
                                continue

                        # Проверка кулдауна
                        last_alert = self.last_alert_time.get(symbol, 0)
                        cooldown_seconds = getattr(
                            config, "COOLDOWN_SECONDS", getattr(config, "COOLDOWN_MINUTES", 0) * 60
                        )
                        if current_time - last_alert <= cooldown_seconds:
                            continue

                        # Логируем начало проверки (периодически, чтобы не спамить)
                        # Используем счетчик для более равномерного логирования
                        log_key_check = f"check_{active_strategy_name}_{symbol}"
                        if not hasattr(self, "_check_log_counter"):
                            self._check_log_counter = {}
                        check_counter = self._check_log_counter.get(log_key_check, 0)
                        self._check_log_counter[log_key_check] = check_counter + 1

                        # Логируем каждые 10 проверок (примерно раз в 10 секунд)
                        if config.CONSOLE_LOG and check_counter % 10 == 0:
                            strategy_display = {
                                "mean_reversion": "🔄 Mean Reversion",
                                "micro_trend": "📈 Micro-Trend",
                                "range_trading": "📊 Range Trading",
                            }.get(active_strategy_name, active_strategy_name)
                            print(
                                f"{Fore.LIGHTBLACK_EX}🔍 {strategy_display}: проверка {symbol}... (проверка #{check_counter + 1}){Style.RESET_ALL}"
                            )

                        # Вызываем активную стратегию
                        try:
                            context = await active_strategy.analyze(
                                symbol=symbol,
                                exchange=self.exchange,
                                orderbook_manager=self.orderbook_manager,
                                sliding_window=self.sliding_window,
                                market_regime=market_regime_data,
                                current_price=current_price,
                            )
                        except Exception as e:
                            if config.CONSOLE_LOG:
                                print(
                                    f"{Fore.RED}❌ Ошибка анализа {symbol} ({active_strategy_name}): {e}{Style.RESET_ALL}"
                                )
                            continue

                        if context:
                            # Сигнал найден
                            trigger_msg = context.get(
                                "trigger_msg", context.get("trigger", active_strategy_name.upper())
                            )
                            strategy_name = context.get("strategy", active_strategy_name)

                            if config.CONSOLE_LOG:
                                print(
                                    f"{Fore.CYAN}⚡ {trigger_msg}: {symbol} | Стратегия: {strategy_name} | Цена: ${current_price:.6f}{Style.RESET_ALL}"
                                )

                            # Логируем сигнал
                            self.storage.log_signal(
                                symbol=symbol,
                                trigger=trigger_msg,
                                price=context["price"],
                                rsi=context.get("rsi", 0),
                                ob_ratio=context.get("ob_ratio", 0),
                                spread=context.get("spread", 0),
                                vol_delta=volume,
                                price_jump=0.0,
                                decision="accepted",
                                reason="ok",
                                zscore=None,
                                rejection_reasons=None,
                                filter_results=None,
                                strategy=strategy_name,
                            )

                            if config.CONSOLE_LOG:
                                print(
                                    f"{Fore.GREEN}   >>> ✅ Сигнал принят ({strategy_name}), готовим сделку{Style.RESET_ALL}"
                                )

                            # Отправляем в очередь исполнения
                            await self.executor.execution_queue.put_signal(
                                symbol, context["plan"], context["price"], strategy=strategy_name
                            )

                            self.dynamic_blacklist[symbol] = time.time() + (config.COOLDOWN_MINUTES * 60)
                            self.last_alert_time[symbol] = current_time
                        else:
                            # Сигнал не найден - логируем отклонение (редко, чтобы не спамить)
                            # Используем счетчик для более равномерного логирования
                            log_key = f"{active_strategy_name}_{symbol}"
                            if not hasattr(self, "_strategy_log_counter"):
                                self._strategy_log_counter = {}
                            counter = self._strategy_log_counter.get(log_key, 0)
                            self._strategy_log_counter[log_key] = counter + 1

                            # Пишем отклонение в БД (кроме spike) с причиной от стратегии
                            if active_strategy_name != "spike":
                                reject_reason = (
                                    getattr(active_strategy, "last_reject_reason", None) or "conditions_not_met"
                                )
                                self.storage.log_signal(
                                    symbol=symbol,
                                    trigger=f"{active_strategy_name.upper()}_REJECT",
                                    price=current_price,
                                    rsi=0,
                                    ob_ratio=0,
                                    spread=0,
                                    vol_delta=0,
                                    price_jump=0.0,
                                    decision="rejected",
                                    reason=reject_reason,
                                    strategy=active_strategy_name,
                                )

                            # Логируем каждые 30 проверок (примерно раз в 30 секунд при проверке каждую секунду)
                            if config.CONSOLE_LOG and counter % 30 == 0:
                                strategy_display = {
                                    "mean_reversion": "🔄 Mean Reversion",
                                    "micro_trend": "📈 Micro-Trend",
                                    "range_trading": "📊 Range Trading",
                                }.get(active_strategy_name, active_strategy_name)
                                print(
                                    f"{Fore.LIGHTBLACK_EX}   ℹ️ {strategy_display}: {symbol} - условия не выполнены (проверка #{counter + 1}){Style.RESET_ALL}"
                                )

                        continue  # Пропускаем spike логику для других стратегий

                    # Spike стратегия (существующая логика)
                    if not is_spike:
                        continue

                    zscore = self.volume_spike_detector.get_zscore(symbol)

                    # Проверка на None (на всякий случай)
                    if zscore is None:
                        continue

                    # Получить orderbook один раз (используется для OBI и цены)
                    ob = self.orderbook_manager.get_or_create(symbol)

                    # Проверка кластеризации всплесков (если включено) с адаптивной логикой
                    spike_cluster_enabled = getattr(config, "SPIKE_CLUSTER_ENABLED", True)
                    is_cluster = False
                    spike_cluster_count = 0
                    obi_improvement = False
                    adaptive_clustering = getattr(config, "SPIKE_CLUSTER_ADAPTIVE", True)
                    cluster_bypass_threshold = getattr(config, "SPIKE_CLUSTER_ZSCORE_BYPASS", 4.5)

                    # Bypass кластеризации для экстремальных всплесков
                    bypass_cluster = False
                    if adaptive_clustering and zscore and zscore >= cluster_bypass_threshold:
                        bypass_cluster = True

                    if spike_cluster_enabled and not bypass_cluster:
                        is_cluster = self.volume_spike_detector.is_spike_cluster(symbol)
                        spike_cluster_count = self.volume_spike_detector.get_spike_count(symbol)

                        # Проверка улучшения OBI
                        current_obi = ob.calculate_obi()

                        if current_obi is not None:
                            previous_obi = self.previous_obi.get(symbol)
                            if previous_obi is not None and current_obi > previous_obi:
                                obi_improvement = True
                            self.previous_obi[symbol] = current_obi

                        # Адаптивная логика: для средних всплесков (3.5 < zscore < 4.5) требуем OBI improvement
                        if adaptive_clustering and zscore:
                            if zscore > 3.5:
                                # Разрешить одиночный всплеск с улучшением OBI
                                spike_with_obi_enabled = getattr(config, "SPIKE_WITH_OBI_IMPROVEMENT_ENABLED", True)
                                if not is_cluster and not (spike_with_obi_enabled and obi_improvement):
                                    continue
                            else:
                                # Для слабых всплесков (zscore <= 3.5) требуем кластер
                                if not is_cluster:
                                    continue
                        else:
                            # Стандартная логика: требуем кластер ИЛИ OBI improvement
                            spike_with_obi_enabled = getattr(config, "SPIKE_WITH_OBI_IMPROVEMENT_ENABLED", True)
                            if not is_cluster and not (spike_with_obi_enabled and obi_improvement):
                                continue

                    # Увеличиваем счетчик всплесков для авторанжирования
                    if getattr(config, "AUTO_RANK_SYMBOLS", False):
                        self.symbol_spike_count[symbol] = self.symbol_spike_count.get(symbol, 0) + 1

                    # Получить текущую цену из orderbook или exchange
                    current_price = ob.get_best_bid() or ob.get_best_ask()

                    if not current_price:
                        # Fallback на exchange
                        try:
                            ticker = await self.exchange.fetch_ticker(symbol)
                            current_price = ticker["last"]
                        except Exception:
                            continue

                    # Проверка кулдауна
                    last_alert = self.last_alert_time.get(symbol, 0)
                    cooldown_seconds = getattr(config, "COOLDOWN_SECONDS", getattr(config, "COOLDOWN_MINUTES", 0) * 60)
                    if current_time - last_alert <= cooldown_seconds:
                        continue

                    trigger_msg = "VOLUME_SPIKE"
                    if is_cluster:
                        trigger_msg = f"VOLUME_CLUSTER({spike_cluster_count})"
                    elif obi_improvement:
                        trigger_msg = "VOLUME_SPIKE+OBI"

                    if config.CONSOLE_LOG:
                        cluster_info = f" | Cluster: {spike_cluster_count}" if is_cluster else ""
                        obi_info = " | OBI↑" if obi_improvement else ""
                        print(
                            f"{Fore.CYAN}⚡ {trigger_msg} (Z={zscore:.2f}): {symbol} | Объем: ${volume:,.0f}{cluster_info}{obi_info}{Style.RESET_ALL}"
                        )

                    # Полный анализ контекста (передаем zscore)
                    percentage = 0.0  # В WebSocket режиме процент берем из другого источника
                    context, reason = await self.signal_processor.analyze_full_context(
                        symbol, percentage, self.dynamic_blacklist, zscore=zscore
                    )

                    # Получить rejection_reasons и filter_results из контекста (если есть)
                    rejection_reasons = context.get("rejection_reasons", []) if context else []
                    filter_results = context.get("filter_results", {}) if context else {}

                    if context:
                        if config.CONSOLE_LOG:
                            print(f"{Fore.GREEN}   >>> ✅ Сигнал принят, готовим сделку{Style.RESET_ALL}")

                        # Получить данные режима рынка и тренда для логирования
                        market_regime = context.get("market_regime", "UNKNOWN")
                        trend_data = context.get("trend_data", {})
                        trend_1h = trend_data.get("trend_1h", {}).get("is_uptrend", None)
                        trend_4h = trend_data.get("trend_4h", {}).get("is_uptrend", None)

                        self.storage.log_signal(
                            symbol=symbol,
                            trigger=trigger_msg,
                            price=context["price"],
                            rsi=context["rsi"],
                            ob_ratio=context["ob_ratio"],
                            spread=context["spread"],
                            vol_delta=volume,
                            price_jump=0.0,
                            decision="accepted",
                            reason="ok",
                            market_regime=market_regime,
                            trend_1h="UP" if trend_1h else "DOWN" if trend_1h is False else "UNKNOWN",
                            trend_4h="UP" if trend_4h else "DOWN" if trend_4h is False else "UNKNOWN",
                            spike_cluster_count=spike_cluster_count,
                            obi_improvement=obi_improvement,
                            zscore=zscore,
                            rejection_reasons={"reasons": rejection_reasons} if rejection_reasons else None,
                            filter_results=filter_results if filter_results else None,
                            strategy="spike",
                        )

                        # Добавить zscore в plan для использования в execute_trade
                        context["plan"]["zscore"] = zscore

                        # Отправить сигнал в очередь исполнения
                        await self.executor.execution_queue.put_signal(
                            symbol, context["plan"], context["price"], strategy="spike"
                        )

                        self.dynamic_blacklist[symbol] = time.time() + (config.COOLDOWN_MINUTES * 60)
                        self.last_alert_time[symbol] = current_time
                    else:
                        self.storage.log_signal(
                            symbol=symbol,
                            trigger=trigger_msg,
                            price=current_price,
                            rsi=0,
                            ob_ratio=0,
                            spread=0,
                            vol_delta=volume,
                            price_jump=0.0,
                            decision="rejected",
                            reason=reason,
                            spike_cluster_count=spike_cluster_count,
                            obi_improvement=obi_improvement,
                            zscore=zscore,
                            rejection_reasons={"reasons": rejection_reasons} if rejection_reasons else None,
                            filter_results=filter_results if filter_results else None,
                        )
                        if config.CONSOLE_LOG and "Penalty" not in reason:
                            print(f"{Fore.YELLOW}   >>> 🚫 Отказ по фильтрам: {reason}{Style.RESET_ALL}")

                await asyncio.sleep(1)  # Проверка каждую секунду

            except Exception as e:
                if config.CONSOLE_LOG:
                    print(f"{Fore.RED}⚠️ Ошибка в WebSocket strategy loop: {e}{Style.RESET_ALL}")
                self.storage.log_event("error", "websocket_strategy_loop", {"error": str(e)})
                await asyncio.sleep(1)

    async def _rest_strategy_loop(self):
        """Цикл анализа стратегии в REST режиме (v16 совместимость)."""
        from strategies.mean_reversion import MeanReversionStrategy
        from strategies.micro_trend import MicroTrendStrategy
        from strategies.range_trading import RangeTradingStrategy
        from strategies.signals import SignalProcessor
        from strategies.strategy_router import StrategyRouter

        signal_processor = SignalProcessor(self.exchange)

        # Инициализация Strategy Router для REST режима
        if not self.strategy_router:
            self.strategy_router = StrategyRouter()
            # Spike стратегия не используется в REST режиме (нет WebSocket данных)
            # Регистрируем только другие стратегии
            range_strategy = RangeTradingStrategy(self.exchange, signal_processor)
            self.strategy_router.register_strategy(range_strategy)
            mean_reversion_strategy = MeanReversionStrategy(self.exchange, signal_processor)
            self.strategy_router.register_strategy(mean_reversion_strategy)
            micro_trend_strategy = MicroTrendStrategy(self.exchange, signal_processor, None)
            self.strategy_router.register_strategy(micro_trend_strategy)

        while True:
            try:
                tickers = await self.exchange.fetch_tickers()
                self.current_tickers = tickers

                await self.executor.monitor_paper_positions(tickers)

                if self.paused:
                    now = time.time()
                    if config.CONSOLE_LOG and (now - self._last_pause_log) > 10:
                        print(f"{Fore.YELLOW}⏸ Пауза: анализ рынка остановлен (ожидаю команду /start){Style.RESET_ALL}")
                        self._last_pause_log = now
                else:
                    await self._detect_anomalies_rest(tickers, signal_processor)

                # Heartbeat
                self.storage.heartbeat()

            except Exception as e:
                if config.CONSOLE_LOG:
                    print(f"{Fore.RED}⚠️ Ошибка цикла: {e}{Style.RESET_ALL}")
                self.storage.log_event("error", "main_loop", {"error": str(e)})

            await asyncio.sleep(config.POLL_INTERVAL)

    async def _detect_anomalies_rest(self, tickers, signal_processor):
        """Обнаружение аномалий в REST режиме (портировано из v16)."""
        current_ts = time.time()

        # Дашборд
        valid_coins = sum(1 for v in tickers.values() if v["quoteVolume"] > config.MIN_24H_VOLUME)
        btc_price = tickers.get("BTC/USDT:USDT", {}).get("last", 0)

        if not config.CONSOLE_LOG:
            time_now = datetime.now().strftime("%H:%M:%S")
            print(f"\r[{time_now}] 🔍 Scan: {len(tickers)} pairs | Valid: {valid_coins}...", end="")
        else:
            time_now = datetime.now().strftime("%H:%M:%S")
            header = (
                f"\n--- ⏳ ЦИКЛ {time_now} --- "
                f"BTC: ${btc_price:,.0f} | Проходит объемный фильтр: {valid_coins} | "
                f"Открытых бумаг: {len(self.executor.paper_positions)}"
            )
            print(f"{Fore.LIGHTBLACK_EX}{header}{Style.RESET_ALL}")

        # Получаем активную стратегию
        active_strategy = self.strategy_router.get_active_strategy() if self.strategy_router else None
        active_strategy_name = self.strategy_router.get_active_strategy_name() if self.strategy_router else "spike"

        for symbol, data in tickers.items():
            # Проверка игнор-листа (применяется ко всем стратегиям)
            ignore_list = getattr(config, "IGNORE_LIST", [])
            if symbol in ignore_list:
                continue

            current_vol = data["quoteVolume"]
            current_price = data["last"]
            percentage = data.get("percentage", 0)

            if symbol not in self.previous_volumes:
                self.previous_volumes[symbol] = current_vol
                self.previous_prices[symbol] = current_price
                continue

            vol_delta = current_vol - self.previous_volumes[symbol]
            prev_price = self.previous_prices[symbol]
            price_delta_percent = 0
            if prev_price > 0:
                price_delta_percent = ((current_price - prev_price) / prev_price) * 100

            # Если активна не spike стратегия, используем роутер
            if active_strategy_name != "spike" and active_strategy:
                # Проверка кулдауна
                last_alert = self.last_alert_time.get(symbol, 0)
                cooldown_seconds = getattr(config, "COOLDOWN_SECONDS", getattr(config, "COOLDOWN_MINUTES", 0) * 60)
                if current_ts - last_alert > cooldown_seconds:
                    # Получаем режим рынка
                    market_regime_data = None
                    if signal_processor and signal_processor.regime_detector:
                        try:
                            market_regime_data = await signal_processor.regime_detector.detect_regime(
                                symbol, self.exchange, timeframes=["1h", "4h"]
                            )
                        except Exception as e:
                            if config.CONSOLE_LOG:
                                print(
                                    f"{Fore.YELLOW}⚠️ Ошибка определения режима рынка для {symbol}: {e}{Style.RESET_ALL}"
                                )
                            pass

                    # Логируем начало проверки (периодически)
                    # Используем счетчик для более равномерного логирования
                    log_key_check = f"check_{active_strategy_name}_{symbol}"
                    if not hasattr(self, "_check_log_counter"):
                        self._check_log_counter = {}
                    check_counter = self._check_log_counter.get(log_key_check, 0)
                    self._check_log_counter[log_key_check] = check_counter + 1

                    # Логируем каждые 5 проверок (примерно раз в 10 секунд при проверке каждые 2 секунды)
                    if config.CONSOLE_LOG and check_counter % 5 == 0:
                        strategy_display = {
                            "mean_reversion": "🔄 Mean Reversion",
                            "micro_trend": "📈 Micro-Trend",
                            "range_trading": "📊 Range Trading",
                        }.get(active_strategy_name, active_strategy_name)
                        print(
                            f"{Fore.LIGHTBLACK_EX}🔍 {strategy_display}: проверка {symbol}... (проверка #{check_counter + 1}){Style.RESET_ALL}"
                        )

                    # Вызываем активную стратегию
                    try:
                        context = await active_strategy.analyze(
                            symbol=symbol,
                            exchange=self.exchange,
                            orderbook_manager=None,
                            sliding_window=None,
                            market_regime=market_regime_data,
                            current_price=current_price,
                        )
                    except Exception as e:
                        if config.CONSOLE_LOG:
                            print(
                                f"{Fore.RED}❌ Ошибка анализа {symbol} ({active_strategy_name}): {e}{Style.RESET_ALL}"
                            )
                        continue

                    if context:
                        # Сигнал найден
                        trigger_msg = context.get("trigger_msg", context.get("trigger", active_strategy_name.upper()))
                        strategy_name = context.get("strategy", active_strategy_name)

                        if config.CONSOLE_LOG:
                            print(
                                f"{Fore.CYAN}⚡ {trigger_msg}: {symbol} | Стратегия: {strategy_name} | Цена: ${current_price:.6f}{Style.RESET_ALL}"
                            )

                        # Логируем сигнал
                        self.storage.log_signal(
                            symbol=symbol,
                            trigger=trigger_msg,
                            price=context["price"],
                            rsi=context.get("rsi", 0),
                            ob_ratio=context.get("ob_ratio", 0),
                            spread=context.get("spread", 0),
                            vol_delta=0,
                            price_jump=0.0,
                            decision="accepted",
                            reason="ok",
                            zscore=None,
                            rejection_reasons=None,
                            filter_results=None,
                            strategy=strategy_name,
                        )

                        if config.CONSOLE_LOG:
                            print(
                                f"{Fore.GREEN}   >>> ✅ Сигнал принят ({strategy_name}), готовим сделку{Style.RESET_ALL}"
                            )

                        # Исполняем сделку
                        success = await self.executor.execute_trade(
                            symbol, context["plan"], context["price"], strategy=strategy_name
                        )
                        if success:
                            self.dynamic_blacklist[symbol] = time.time() + (config.COOLDOWN_MINUTES * 60)
                            self.last_alert_time[symbol] = current_ts
                    else:
                        # Сигнал не найден - логируем отклонение (редко)
                        # Используем счетчик для более равномерного логирования
                        log_key = f"{active_strategy_name}_{symbol}"
                        if not hasattr(self, "_strategy_log_counter"):
                            self._strategy_log_counter = {}
                        counter = self._strategy_log_counter.get(log_key, 0)
                        self._strategy_log_counter[log_key] = counter + 1

                        # Пишем отклонение в БД (кроме spike) с причиной от стратегии
                        if active_strategy_name != "spike":
                            reject_reason = getattr(active_strategy, "last_reject_reason", None) or "conditions_not_met"
                            self.storage.log_signal(
                                symbol=symbol,
                                trigger=f"{active_strategy_name.upper()}_REJECT",
                                price=current_price,
                                rsi=0,
                                ob_ratio=0,
                                spread=0,
                                vol_delta=0,
                                price_jump=0.0,
                                decision="rejected",
                                reason=reject_reason,
                                strategy=active_strategy_name,
                            )

                        # Логируем каждые 10 проверок (примерно раз в 20 секунд при проверке каждые 2 секунды)
                        if config.CONSOLE_LOG and counter % 10 == 0:
                            strategy_display = {
                                "mean_reversion": "🔄 Mean Reversion",
                                "micro_trend": "📈 Micro-Trend",
                                "range_trading": "📊 Range Trading",
                            }.get(active_strategy_name, active_strategy_name)
                            print(
                                f"{Fore.LIGHTBLACK_EX}   ℹ️ {strategy_display}: {symbol} - условия не выполнены (проверка #{counter + 1}){Style.RESET_ALL}"
                            )

            # Триггеры для spike стратегии
            is_volume_spike = vol_delta > config.SPIKE_THRESHOLD_USDT
            target_price_jump = getattr(config, "PRICE_JUMP_PERCENT", 0.2)
            is_price_spike = price_delta_percent > target_price_jump

            # Обработка сигнала spike стратегии (только если активна spike)
            if active_strategy_name == "spike" and (is_volume_spike or is_price_spike) and percentage > 0:
                last_alert = self.last_alert_time.get(symbol, 0)
                cooldown_seconds = getattr(config, "COOLDOWN_SECONDS", getattr(config, "COOLDOWN_MINUTES", 0) * 60)
                if current_ts - last_alert > cooldown_seconds:
                    if config.CONSOLE_LOG:
                        trigger_msg = "VOL" if is_volume_spike else "PRICE"
                        if is_volume_spike and is_price_spike:
                            trigger_msg = "COMBO"
                        print(
                            f"{Fore.CYAN}⚡ Триггер ({trigger_msg}): {symbol:<10} | "
                            f"Прирост объема: ${vol_delta:,.0f} | Прыжок цены: {price_delta_percent:.2f}%{Style.RESET_ALL}"
                        )

                    # В REST режиме zscore не рассчитывается, передаем None
                    context, reason = await signal_processor.analyze_full_context(
                        symbol, percentage, self.dynamic_blacklist, zscore=None
                    )

                    # Получить rejection_reasons и filter_results из контекста (если есть)
                    rejection_reasons = context.get("rejection_reasons", []) if context else []
                    filter_results = context.get("filter_results", {}) if context else {}

                    if context:
                        if config.CONSOLE_LOG:
                            print(f"{Fore.GREEN}   >>> ✅ Сигнал принят, готовим сделку{Style.RESET_ALL}")

                        self.storage.log_signal(
                            symbol=symbol,
                            trigger=trigger_msg,
                            price=context["price"],
                            rsi=context["rsi"],
                            ob_ratio=context["ob_ratio"],
                            spread=context["spread"],
                            vol_delta=vol_delta,
                            price_jump=price_delta_percent,
                            decision="accepted",
                            reason="ok",
                        )

                        success = await self.executor.execute_trade(
                            symbol, context["plan"], context["price"], strategy=strategy_name
                        )
                        if success:
                            self.dynamic_blacklist[symbol] = time.time() + (config.COOLDOWN_MINUTES * 60)
                            self.last_alert_time[symbol] = current_ts
                    else:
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
                            reason=reason,
                            zscore=None,  # В REST режиме zscore не рассчитывается
                            rejection_reasons={"reasons": rejection_reasons} if rejection_reasons else None,
                            filter_results=filter_results if filter_results else None,
                        )
                        if config.CONSOLE_LOG and "Penalty" not in reason:
                            print(f"{Fore.YELLOW}   >>> 🚫 Отказ по фильтрам: {reason}{Style.RESET_ALL}")

            self.previous_volumes[symbol] = current_vol
            self.previous_prices[symbol] = current_price

    async def _rank_symbols(self) -> list:
        """
        Ранжирование символов на основе WebSocket метрик.

        Returns:
            list: Отсортированный список символов (лучшие первыми)
        """
        if not self.use_websocket:
            return []

        current_time = time.time()
        all_volumes = self.sliding_window.get_all_volumes(current_time)

        symbol_scores = []

        # Получаем все доступные тикеры для проверки минимального объема
        try:
            tickers = await self.exchange.fetch_tickers()
        except Exception:
            tickers = {}

        min_volume = getattr(config, "AUTO_RANK_MIN_VOLUME_USDT", 1000000)
        ignore_list = getattr(config, "IGNORE_LIST", [])

        # Получаем все символы: из sliding_window + все доступные с биржи (для новых символов)
        # ВАЖНО: фильтруем IGNORE_LIST для символов из sliding_window
        symbols_to_rank = set()
        for symbol in all_volumes.keys():
            if symbol not in ignore_list:
                symbols_to_rank.add(symbol)

        # Добавляем все доступные символы с биржи, которые проходят фильтры
        for symbol, ticker in tickers.items():
            if "/USDT:USDT" not in symbol:
                continue
            if symbol in ignore_list:
                continue
            quote_volume = ticker.get("quoteVolume", 0)
            if quote_volume and quote_volume >= min_volume:
                symbols_to_rank.add(symbol)

        # Ранжируем все символы
        for symbol in symbols_to_rank:
            # Дополнительная проверка IGNORE_LIST (на случай если что-то пропустили)
            if symbol in ignore_list:
                continue

            # Получаем объем из sliding_window (может быть 0 для новых символов)
            volume = all_volumes.get(symbol, 0.0)

            # Проверка минимального объема (24h) - уже проверено выше, но для надежности
            ticker = tickers.get(symbol, {})
            quote_volume = ticker.get("quoteVolume", 0)
            if not quote_volume or quote_volume < min_volume:
                continue

            # Метрики для ранжирования
            zscore = self.volume_spike_detector.get_zscore(symbol)
            if zscore is None:
                zscore = 0.0

            # Количество всплесков за период
            spike_count = self.symbol_spike_count.get(symbol, 0)

            # Средний спред из orderbook
            ob = self.orderbook_manager.get_or_create(symbol)
            best_bid = ob.get_best_bid()
            best_ask = ob.get_best_ask()
            spread_pct = 0.0
            if best_bid and best_ask and best_bid > 0:
                spread_pct = ((best_ask - best_bid) / best_bid) * 100

            # Оценка: комбинация объема, Z-Score, частоты всплесков, низкого спреда
            # Формула: volume_weight * volume + zscore_weight * zscore + spike_weight * spike_count - spread_penalty * spread
            volume_weight = 0.3
            zscore_weight = 0.4
            spike_weight = 0.2
            spread_penalty = 0.1

            # Нормализуем volume (логарифмическая шкала)
            normalized_volume = min(volume / 100000, 10.0)  # макс 10 баллов

            score = (
                volume_weight * normalized_volume
                + zscore_weight * min(zscore, 5.0)  # макс 5 баллов
                + spike_weight * min(spike_count, 20)  # макс 20 всплесков = 4 балла
                + spread_penalty * max(0, 1.0 - spread_pct)  # штраф за высокий спред
            )

            symbol_scores.append(
                (
                    symbol,
                    score,
                    {
                        "volume": volume,
                        "zscore": zscore,
                        "spike_count": spike_count,
                        "spread_pct": spread_pct,
                        "quote_volume_24h": quote_volume,
                    },
                )
            )

        # Сортируем по убыванию score
        symbol_scores.sort(key=lambda x: x[1], reverse=True)

        if config.CONSOLE_LOG and symbol_scores:
            print(f"{Fore.CYAN}📊 Ранжирование символов: найдено {len(symbol_scores)} кандидатов{Style.RESET_ALL}")
            top_5 = symbol_scores[:5]
            for idx, (sym, score, metrics) in enumerate(top_5, 1):
                print(
                    f"  {idx}. {sym}: score={score:.2f} (vol=${metrics['volume']:,.0f}, Z={metrics['zscore']:.2f}, spikes={metrics['spike_count']}, spread={metrics['spread_pct']:.3f}%)"
                )

        return [sym for sym, _, _ in symbol_scores]

    async def _get_initial_symbols(self) -> list:
        """
        Получить начальный список символов с биржи для авторанжирования.

        Returns:
            list: Список символов, прошедших базовые фильтры
        """
        try:
            tickers = await self.exchange.fetch_tickers()
            min_volume = getattr(config, "AUTO_RANK_MIN_VOLUME_USDT", 1000000)
            ignore_list = getattr(config, "IGNORE_LIST", [])

            candidates = []
            for symbol, ticker in tickers.items():
                # Фильтры
                if "/USDT:USDT" not in symbol:
                    continue
                if symbol in ignore_list:
                    continue

                quote_volume = ticker.get("quoteVolume", 0)
                if quote_volume and quote_volume >= min_volume:
                    candidates.append(symbol)

            # Сортируем по объему и берем топ-N для начальной подписки
            candidates.sort(key=lambda s: tickers[s].get("quoteVolume", 0), reverse=True)
            top_n = getattr(config, "AUTO_RANK_TOP_N", 20)

            return candidates[:top_n]
        except Exception as e:
            if config.CONSOLE_LOG:
                print(f"{Fore.YELLOW}⚠️ Ошибка получения начальных символов: {e}{Style.RESET_ALL}")
            # Fallback на базовый список
            return getattr(config, "WEBSOCKET_SYMBOLS", ["BTC/USDT:USDT", "ETH/USDT:USDT"])

    async def _auto_rank_loop(self):
        """Фоновая задача для автоматического обновления списка символов."""
        if not getattr(config, "AUTO_RANK_SYMBOLS", False):
            return

        interval_seconds = getattr(config, "AUTO_RANK_INTERVAL_MINUTES", 30) * 60
        top_n = getattr(config, "AUTO_RANK_TOP_N", 20)

        if config.CONSOLE_LOG:
            print(
                f"{Fore.GREEN}🤖 Авторанжирование включено: обновление каждые {interval_seconds // 60} минут, топ-{top_n} символов{Style.RESET_ALL}"
            )

        # Сразу получаем начальный список символов с биржи и обновляем список в websocket_client
        # Это нужно сделать ДО первого подключения WebSocket, чтобы он использовал правильный список
        if config.CONSOLE_LOG:
            print(f"{Fore.CYAN}📡 Получение начального списка символов с биржи...{Style.RESET_ALL}")
        initial_symbols = await self._get_initial_symbols()
        if initial_symbols and hasattr(self, "websocket_client") and self.websocket_client:
            # Обновляем список символов в websocket_client ДО подключения
            # Если WebSocket еще не подключен, update_subscriptions просто обновит self.symbols
            self.websocket_client.symbols = initial_symbols
            if config.CONSOLE_LOG:
                print(
                    f"{Fore.GREEN}✅ Начальный список символов установлен: {len(initial_symbols)} символов{Style.RESET_ALL}"
                )
                print(
                    f"{Fore.CYAN}   Символы: {', '.join([s.split(':')[0] for s in initial_symbols[:10]])}{'...' if len(initial_symbols) > 10 else ''}{Style.RESET_ALL}"
                )

        # Ждем подключения WebSocket и затем обновляем подписки если нужно
        max_wait = 30  # максимум 30 секунд ожидания
        waited = 0
        if config.CONSOLE_LOG:
            print(f"{Fore.CYAN}⏳ Ожидание подключения WebSocket для обновления подписок...{Style.RESET_ALL}")
        while waited < max_wait:
            if hasattr(self, "websocket_client") and self.websocket_client and self.websocket_client.ws:
                if config.CONSOLE_LOG:
                    print(
                        f"{Fore.GREEN}✅ WebSocket подключен, обновляю подписки на {len(initial_symbols)} символов{Style.RESET_ALL}"
                    )
                # Обновляем подписки после подключения
                if initial_symbols:
                    await self.websocket_client.update_subscriptions(initial_symbols)
                break
            await asyncio.sleep(1)
            waited += 1

        if waited >= max_wait:
            if config.CONSOLE_LOG:
                print(
                    f"{Fore.YELLOW}⚠️ WebSocket не подключился за {max_wait} секунд, подписки будут обновлены при подключении{Style.RESET_ALL}"
                )

        # Ждем накопления данных перед первым ранжированием
        await asyncio.sleep(60)  # 1 минута на накопление данных

        while True:
            try:
                # Ранжируем символы
                ranked_symbols = await self._rank_symbols()

                if not ranked_symbols:
                    if config.CONSOLE_LOG:
                        print(f"{Fore.YELLOW}⚠️ Нет символов для ранжирования, пропускаю обновление{Style.RESET_ALL}")
                    await asyncio.sleep(interval_seconds)
                    continue

                # Берем топ-N
                new_symbols = ranked_symbols[:top_n]

                # Проверяем, изменился ли список символов
                current_symbols = set(
                    getattr(self.websocket_client, "symbols", [])
                    if hasattr(self, "websocket_client") and self.websocket_client
                    else []
                )
                new_symbols_set = set(new_symbols)

                if current_symbols != new_symbols_set:
                    # Обновляем подписки WebSocket только если список изменился
                    if hasattr(self, "websocket_client") and self.websocket_client:
                        await self.websocket_client.update_subscriptions(new_symbols)

                        # Очищаем sliding_window и volume_spike_detector от символов, от которых отписались
                        new_symbols_set_for_cleanup = set(new_symbols)
                        if hasattr(self, "sliding_window") and self.sliding_window:
                            removed_count = self.sliding_window.remove_symbols_not_in_list(new_symbols_set_for_cleanup)
                            if removed_count > 0 and config.CONSOLE_LOG:
                                print(
                                    f"{Fore.YELLOW}🧹 Очищено {removed_count} символов из sliding_window{Style.RESET_ALL}"
                                )

                        if hasattr(self, "volume_spike_detector") and self.volume_spike_detector:
                            removed_count = self.volume_spike_detector.remove_symbols_not_in_list(
                                new_symbols_set_for_cleanup
                            )
                            if removed_count > 0 and config.CONSOLE_LOG:
                                print(
                                    f"{Fore.YELLOW}🧹 Очищено {removed_count} символов из volume_spike_detector{Style.RESET_ALL}"
                                )

                        if config.CONSOLE_LOG:
                            print(f"{Fore.GREEN}✅ Обновлены подписки: {len(new_symbols)} символов{Style.RESET_ALL}")
                            print(
                                f"{Fore.CYAN}   Новые символы: {', '.join([s.split(':')[0] for s in new_symbols[:10]])}{'...' if len(new_symbols) > 10 else ''}{Style.RESET_ALL}"
                            )
                else:
                    if config.CONSOLE_LOG:
                        print(
                            f"{Fore.LIGHTBLACK_EX}ℹ️ Список символов не изменился, подписки не обновлены{Style.RESET_ALL}"
                        )

                # Сбрасываем счетчик всплесков для нового периода
                self.symbol_spike_count.clear()

            except Exception as e:
                if config.CONSOLE_LOG:
                    print(f"{Fore.RED}⚠️ Ошибка авторанжирования: {e}{Style.RESET_ALL}")
                self.storage.log_event("error", "auto_rank_loop", {"error": str(e)})

            await asyncio.sleep(interval_seconds)

    async def run(self):
        """Запуск главного цикла."""
        print(f"\n{Fore.GREEN}🚀 Crypro HFT Started...{Style.RESET_ALL}")
        mode_str = "WebSocket" if self.use_websocket else "REST"
        print(f"{Fore.CYAN}📡 Режим: {mode_str}{Style.RESET_ALL}")

        await self.notifier.send_alert(f"🤖 <b>Crypro HFT</b>\nMode: {mode_str}")

        # Запуск Telegram контроллера
        tg_task = asyncio.create_task(self.tg_controller.run())

        # Запуск execution queue worker
        exec_task = asyncio.create_task(self.executor.execution_queue.worker())

        try:
            if self.use_websocket:
                # WebSocket режим
                await self._init_websocket_mode()

                # Если авторанжирование включено, запускаем его ДО старта WebSocket
                # чтобы он мог обновить список символов перед первым подключением
                auto_rank_task = None
                if getattr(config, "AUTO_RANK_SYMBOLS", False):
                    # Запускаем авторанжирование в фоне, но не ждем его завершения
                    auto_rank_task = asyncio.create_task(self._auto_rank_loop())
                    # Даем немного времени на получение начального списка символов
                    await asyncio.sleep(2)

                ws_task = asyncio.create_task(self.websocket_client.start())
                strategy_task = asyncio.create_task(self._websocket_strategy_loop())

                # Мониторинг позиций
                async def monitor_positions():
                    while True:
                        try:
                            # Получаем цены из orderbook или exchange
                            tickers = {}
                            symbols_to_check = list({pos["symbol"] for pos in self.executor.paper_positions.values()})
                            if not symbols_to_check:
                                await asyncio.sleep(2)
                                continue

                            for symbol in symbols_to_check:
                                ob = self.orderbook_manager.get_or_create(symbol)
                                best_bid = ob.get_best_bid()
                                best_ask = ob.get_best_ask()
                                if best_bid and best_ask:
                                    tickers[symbol] = {"last": (best_bid + best_ask) / 2}
                                else:
                                    try:
                                        ticker = await self.exchange.fetch_ticker(symbol)
                                        tickers[symbol] = {"last": ticker["last"]}
                                    except Exception:
                                        pass

                            if tickers:
                                await self.executor.monitor_paper_positions(tickers)
                        except Exception as e:
                            if config.CONSOLE_LOG:
                                print(f"{Fore.YELLOW}⚠️ Ошибка мониторинга позиций: {e}{Style.RESET_ALL}")
                        await asyncio.sleep(2)

                monitor_task = asyncio.create_task(monitor_positions())

                # Собираем все задачи
                tasks_to_run = [ws_task, strategy_task, monitor_task, tg_task, exec_task]
                if auto_rank_task:
                    tasks_to_run.append(auto_rank_task)

                await asyncio.gather(*tasks_to_run)
            else:
                # REST режим (v16 совместимость)
                await asyncio.gather(self._rest_strategy_loop(), tg_task, exec_task)

        except KeyboardInterrupt:
            print(f"\n{Fore.YELLOW}⚠️ Остановка бота...{Style.RESET_ALL}")
        finally:
            await self.close()

    async def close(self):
        """Закрытие соединений."""
        if self.websocket_client:
            await self.websocket_client.stop()
        if hasattr(self.executor.execution_queue, "stop"):
            self.executor.execution_queue.stop()
        await self.exchange.close()
