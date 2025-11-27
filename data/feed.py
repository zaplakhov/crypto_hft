"""
WebSocket Feed для Bybit Public Streams.
Использует библиотеку websockets для получения данных в реальном времени.
"""
import asyncio
import json
import time
import websockets
import config
from typing import Callable, Optional, List, Dict, Any
from colorama import Fore, Style
from core.logger import print


class BybitWebsocketClient:
    """
    WebSocket клиент для Bybit Public Streams.
    Поддерживает автопереподключение и ping/pong.
    """
    
    def __init__(self, symbols: List[str], callbacks: Dict[str, Callable]):
        """
        Инициализация WebSocket клиента.
        
        Args:
            symbols: Список символов для подписки (например, ['BTCUSDT', 'ETHUSDT'])
            callbacks: Словарь callback функций {'publicTrade': func, 'orderbook': func}
        """
        self.symbols = symbols
        self.callbacks = callbacks
        self.ws_url = "wss://stream.bybit.com/v5/public/linear"
        self.ws = None
        self.running = False
        self.reconnect_delay = getattr(config, 'WEBSOCKET_RECONNECT_DELAY', 5)
        self.last_ping_time = 0
        self.ping_interval = 20  # секунды
        self.last_latency_ms = None
        self._reconnect_task = None
        self._subscription_logged = False  # Флаг для логирования подписки только один раз
        
    def _normalize_symbol(self, symbol: str) -> str:
        """Преобразовать символ из формата CCXT в формат Bybit."""
        # BTC/USDT:USDT -> BTCUSDT
        return symbol.replace('/', '').replace(':USDT', '')
    
    async def _subscribe(self):
        """Подписаться на потоки данных."""
        subscriptions = []
        
        # Подписка на publicTrade
        if 'publicTrade' in self.callbacks:
            for symbol in self.symbols:
                normalized = self._normalize_symbol(symbol)
                subscriptions.append(f"publicTrade.{normalized}")
        
        # Подписка на orderbook.50
        if 'orderbook' in self.callbacks:
            for symbol in self.symbols:
                normalized = self._normalize_symbol(symbol)
                subscriptions.append(f"orderbook.50.{normalized}")
        
        if not subscriptions:
            return
        
        subscribe_msg = {
            "op": "subscribe",
            "args": subscriptions
        }
        
        await self.ws.send(json.dumps(subscribe_msg))
        if config.CONSOLE_LOG:
            print(f"{Fore.CYAN}📡 Подписка на WebSocket потоки: {len(subscriptions)} каналов{Style.RESET_ALL}")
    
    async def update_subscriptions(self, new_symbols: List[str]):
        """
        Обновить подписки: отписаться от старых, подписаться на новые.
        
        Args:
            new_symbols: Новый список символов для подписки
        """
        if not self.ws:
            # Если WebSocket не подключен, просто обновим список
            self.symbols = new_symbols
            return
        
        old_symbols = set(self.symbols)
        new_symbols_set = set(new_symbols)
        
        # Символы для отписки
        to_unsubscribe = old_symbols - new_symbols_set
        # Символы для подписки
        to_subscribe = new_symbols_set - old_symbols
        
        # Отписка от старых символов
        if to_unsubscribe:
            unsubscribe_args = []
            for symbol in to_unsubscribe:
                normalized = self._normalize_symbol(symbol)
                if 'publicTrade' in self.callbacks:
                    unsubscribe_args.append(f"publicTrade.{normalized}")
                if 'orderbook' in self.callbacks:
                    unsubscribe_args.append(f"orderbook.50.{normalized}")
            
            if unsubscribe_args:
                unsubscribe_msg = {
                    "op": "unsubscribe",
                    "args": unsubscribe_args
                }
                await self.ws.send(json.dumps(unsubscribe_msg))
                if config.CONSOLE_LOG:
                    print(f"{Fore.YELLOW}🔌 Отписка от {len(to_unsubscribe)} символов{Style.RESET_ALL}")
        
        # Подписка на новые символы
        if to_subscribe:
            subscribe_args = []
            for symbol in to_subscribe:
                normalized = self._normalize_symbol(symbol)
                if 'publicTrade' in self.callbacks:
                    subscribe_args.append(f"publicTrade.{normalized}")
                if 'orderbook' in self.callbacks:
                    subscribe_args.append(f"orderbook.50.{normalized}")
            
            if subscribe_args:
                subscribe_msg = {
                    "op": "subscribe",
                    "args": subscribe_args
                }
                await self.ws.send(json.dumps(subscribe_msg))
                if config.CONSOLE_LOG:
                    print(f"{Fore.GREEN}📡 Подписка на {len(to_subscribe)} новых символов{Style.RESET_ALL}")
        
        # ВАЖНО: Обновляем список символов после всех операций
        self.symbols = new_symbols
        if config.CONSOLE_LOG:
            print(f"{Fore.CYAN}📋 Активные подписки: {len(self.symbols)} символов{Style.RESET_ALL}")
    
    async def _ping(self):
        """Отправить ping для поддержания соединения."""
        ping_msg = {"op": "ping"}
        await self.ws.send(json.dumps(ping_msg))
        self.last_ping_time = time.time()
    
    async def _handle_message(self, message: str):
        """Обработка входящих сообщений от WebSocket."""
        try:
            data = json.loads(message)
            
            # Обработка pong ответа
            if data.get("op") == "pong":
                if self.last_ping_time > 0:
                    latency_ms = (time.time() - self.last_ping_time) * 1000
                    self.last_latency_ms = latency_ms
                return
            
            # Обработка подписки
            if data.get("success") is not None:
                # Логируем только при первой подписке или при ошибке
                if config.CONSOLE_LOG:
                    if data.get("success"):
                        if not self._subscription_logged:
                            print(f"{Fore.GREEN}✅ WebSocket подписка успешна{Style.RESET_ALL}")
                            self._subscription_logged = True
                    else:
                        print(f"{Fore.RED}❌ WebSocket подписка неудачна: {data.get('ret_msg', 'Unknown')}{Style.RESET_ALL}")
                return
            
            # Обработка данных
            topic = data.get("topic", "")
            
            if topic.startswith("publicTrade."):
                if 'publicTrade' in self.callbacks:
                    callback = self.callbacks['publicTrade']
                    await callback(data)
            
            elif topic.startswith("orderbook.50."):
                if 'orderbook' in self.callbacks:
                    callback = self.callbacks['orderbook']
                    await callback(data)
                    
        except json.JSONDecodeError:
            if config.CONSOLE_LOG:
                print(f"{Fore.YELLOW}⚠️ Невалидный JSON от WebSocket{Style.RESET_ALL}")
        except Exception as e:
            if config.CONSOLE_LOG:
                print(f"{Fore.RED}⚠️ Ошибка обработки WebSocket сообщения: {e}{Style.RESET_ALL}")
    
    async def _reconnect(self):
        """Автопереподключение при разрыве соединения."""
        while self.running:
            try:
                await asyncio.sleep(self.reconnect_delay)
                if not self.running:
                    break
                if config.CONSOLE_LOG:
                    print(f"{Fore.YELLOW}🔄 Переподключение к WebSocket...{Style.RESET_ALL}")
                await self.connect()
                break
            except Exception as e:
                if config.CONSOLE_LOG:
                    print(f"{Fore.RED}⚠️ Ошибка переподключения: {e}{Style.RESET_ALL}")
    
    async def connect(self):
        """Подключение к WebSocket и запуск обработки сообщений."""
        try:
            # Сброс флага логирования при новом подключении
            self._subscription_logged = False
            
            if config.CONSOLE_LOG:
                print(f"{Fore.CYAN}🔌 Подключение к WebSocket: {self.ws_url}{Style.RESET_ALL}")
            
            async with websockets.connect(self.ws_url) as ws:
                self.ws = ws
                await self._subscribe()
                
                # Отправить первый ping сразу для быстрого измерения latency
                await self._ping()
                
                # Запуск ping задачи
                ping_task = asyncio.create_task(self._ping_loop())
                
                # Основной цикл обработки сообщений
                while self.running:
                    try:
                        message = await asyncio.wait_for(ws.recv(), timeout=30.0)
                        await self._handle_message(message)
                    except asyncio.TimeoutError:
                        # Отправляем ping при таймауте
                        await self._ping()
                    except websockets.exceptions.ConnectionClosed:
                        if config.CONSOLE_LOG:
                            print(f"{Fore.YELLOW}⚠️ WebSocket соединение закрыто{Style.RESET_ALL}")
                        break
                    except Exception as e:
                        if config.CONSOLE_LOG:
                            print(f"{Fore.RED}⚠️ Ошибка чтения WebSocket: {e}{Style.RESET_ALL}")
                        break
                
                ping_task.cancel()
                
        except Exception as e:
            if config.CONSOLE_LOG:
                print(f"{Fore.RED}❌ Ошибка подключения к WebSocket: {e}{Style.RESET_ALL}")
            raise
    
    async def _ping_loop(self):
        """Цикл отправки ping для поддержания соединения."""
        while self.running:
            try:
                await asyncio.sleep(self.ping_interval)
                if self.running and self.ws:
                    await self._ping()
            except asyncio.CancelledError:
                break
            except Exception as e:
                if config.CONSOLE_LOG:
                    print(f"{Fore.YELLOW}⚠️ Ошибка ping: {e}{Style.RESET_ALL}")
    
    async def start(self):
        """Запуск WebSocket клиента."""
        self.running = True
        while self.running:
            try:
                await self.connect()
            except Exception as e:
                if config.CONSOLE_LOG:
                    print(f"{Fore.RED}❌ WebSocket ошибка: {e}{Style.RESET_ALL}")
            
            if self.running:
                # Запуск задачи переподключения
                if self._reconnect_task is None or self._reconnect_task.done():
                    self._reconnect_task = asyncio.create_task(self._reconnect())
                    await self._reconnect_task
    
    async def stop(self):
        """Остановка WebSocket клиента."""
        self.running = False
        if self.ws:
            try:
                await self.ws.close()
            except Exception:
                pass
        if self._reconnect_task and not self._reconnect_task.done():
            self._reconnect_task.cancel()

