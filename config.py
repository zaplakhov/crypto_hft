import os
try:
    from dotenv import load_dotenv
except Exception:
    # dotenv опционален для тестов/CI
    def load_dotenv(*args, **kwargs):
        return None
try:
    from colorama import Fore, Style
except Exception:  # pragma: no cover
    class Dummy:
        RED = YELLOW = GREEN = LIGHTBLACK_EX = BLACK = MAGENTA = ""
    class DummyStyle:
        RESET_ALL = ""
        BRIGHT = ""
    Fore = Dummy()
    Style = DummyStyle()

load_dotenv()

# ==========================================
# 🎚️ РЕЖИМЫ РАБОТЫ
# ==========================================
TESTNET_MODE = False        # False = REAL MONEY (Mainnet)
PAPER_TRADING = True        # True = Симуляция (Деньги не тратим)
CONSOLE_LOG = True          # True = Видеть матрицу в консоли

# ==========================================
# 🚨 РУЧНАЯ НАСТРОЙКА ФИЛЬТРОВ 🚨
# (Эти числа применяются ВСЕГДА, и в тесте, и в бою)
# ==========================================

# 1. Чувствительность (Сюда смотрит бот в первую очередь)
MIN_24H_VOLUME = 100000       # $50k (Брать даже неликвид)
SPIKE_THRESHOLD_USDT = 5000  # $1k (Реагировать на любой чих)
PRICE_JUMP_PERCENT = 0.2     # <--- НОВОЕ: Если цена скакнула на 0.2% за 2 сек - ЭТО СИГНАЛ

# 2. Стратегия (Кого пускать)
CHECK_TREND = True          # ОТКЛЮЧЕНО: Игнорируем глобальный тренд
CHECK_RSI = True            # ОТКЛЮЧЕНО: Покупаем даже на хаях
CHECK_SPREAD = True          # ВКЛЮЧЕНО: Но спред разрешим большой
CHECK_ORDERBOOK = True      # ОТКЛЮЧЕНО: Плевать на стены
CHECK_PUMP = True           # ОТКЛЮЧЕНО: Ловим пампы
CHECK_SUPPLY = False         # ОТКЛЮЧЕНО: Не смотрим инфляцию

# 3. Пороги (Для тех модулей, что остались True)
RSI_LIMIT = 85               
ATR_MULTIPLIER = 1.5         
MAX_PUMP_PERCENT = 1000.0    # До +1000% роста
MAX_SPREAD_PERCENT = 2.0     # До 2% спреда (много!)
MAX_SUPPLY_INFLATION = 100.0 
ORDERBOOK_DEPTH = 20        
IMBALANCE_THRESHOLD = 0.5    
TRAIL_AFTER_PCT = 0.5        # % прибыли, после которого включается трейлинг (0 = выкл)
TRAIL_OFFSET_PCT = 0.25      # отступ трейла от максимума в % (пример: 0.25% ниже пика)
TIMEOUT_MINUTES = 20         # закрывать позицию по времени, если 0 - не закрывать

# ==========================================
# 🔑 КЛЮЧИ (НЕ ТРОГАТЬ)
# ==========================================
TG_BOT_TOKEN = os.getenv('TG_BOT_TOKEN')
TG_CHAT_ID = os.getenv('TG_CHAT_ID')

if TESTNET_MODE:
    print(f"{Fore.YELLOW}🚧 ЗАГРУЗКА: TESTNET (SANDBOX){Style.RESET_ALL}")
    BYBIT_API_KEY = os.getenv('BYBIT_TESTNET_API_KEY')
    BYBIT_SECRET = os.getenv('BYBIT_TESTNET_SECRET')
    TRADES_FILE = "trades_testnet.csv"
else:
    print(f"{Fore.RED}🔥 ЗАГРУЗКА: MAINNET (REAL MARKET DATA){Style.RESET_ALL}")
    BYBIT_API_KEY = os.getenv('BYBIT_MAINNET_API_KEY')
    BYBIT_SECRET = os.getenv('BYBIT_MAINNET_SECRET')
    TRADES_FILE = "trades_paper_mainnet.csv"

# --- ТЕХНИЧЕСКИЕ ПАРАМЕТРЫ ---
DEPOSIT_PER_TRADE = 20.0    
MAX_OPEN_POSITIONS = 10      
LEVERAGE = 5                
POLL_INTERVAL = 2.0         
TIMEFRAME = '5m'            
TREND_TIMEFRAME = '1h'      
LOOKBACK_CANDLES = 50       
EMA_PERIOD = 200            
COOLDOWN_MINUTES = 60       
COOLDOWN_SECONDS = 0        # Внутри цикла анализов (анти-спам), 0 = без доп. кулдауна
SUPPLY_FILE = "supply_data.json"
IGNORE_LIST = ['USDC/USDT:USDT'] # Минимальный игнор лист
DB_FILE = "bot_storage.sqlite"   # Хранилище сигналов/сделок/логов
