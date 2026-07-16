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


# Удобный парсер булевых флагов из окружения
def env_flag(name: str, default: bool = False) -> bool:
    return str(os.getenv(name, str(default))).lower() in ("1", "true", "yes", "y", "on")


# ==========================================
# 🎚️ РЕЖИМЫ РАБОТЫ
# ==========================================
TESTNET_MODE = env_flag("TESTNET_MODE", False)  # False = REAL MONEY (Mainnet)
PAPER_TRADING = env_flag("PAPER_TRADING", True)  # True = Симуляция (Деньги не тратим)
CONSOLE_LOG = env_flag("CONSOLE_LOG", True)  # True = Видеть матрицу в консоли
USE_WEBSOCKET = env_flag("USE_WEBSOCKET", False)  # True = WebSocket режим (v17), False = REST (v16)

# ==========================================
# 🚨 РУЧНАЯ НАСТРОЙКА ФИЛЬТРОВ 🚨
# (Эти числа применяются ВСЕГДА, и в тесте, и в бою)
# ==========================================

# 1. Чувствительность (триггеры)
MIN_24H_VOLUME = 5_000_000  # $1M: отсеиваем неликвид
SPIKE_THRESHOLD_USDT = 15_000  # объём за 1 цикл
PRICE_JUMP_PERCENT = 0.6  # скачок цены за цикл

# 2. Стратегия (фильтры)
CHECK_TREND = True
CHECK_RSI = True
CHECK_SPREAD = True
CHECK_ORDERBOOK = True
CHECK_PUMP = True
CHECK_SUPPLY = True  # при желании включить CG

# 3. Пороги
RSI_LIMIT = 70
ATR_MULTIPLIER = 2.5
MAX_PUMP_PERCENT = 30.0  # блокируем, если уже +30%
MAX_SPREAD_PERCENT = 0.5  # спред не шире 0.5%
MAX_SUPPLY_INFLATION = 100.0
ORDERBOOK_DEPTH = 20
IMBALANCE_THRESHOLD = 1.1  # стакан должен быть на стороне бидов
TRAIL_AFTER_PCT = 1.5  # % прибыли, после которого включается трейлинг (0 = выкл)
TRAIL_OFFSET_PCT = 0.5  # отступ трейла от максимума в %
TIMEOUT_MINUTES = 45  # закрывать позицию по времени, если 0 - не закрывать
BREAKEVEN_AFTER_PCT = 0.8  # при прибыли >= X% переносим SL в безубыток (0 = выкл)
PARTIAL_TP_PCT = 1.0  # при прибыли >= X% забираем часть позиции (0 = выкл)
PARTIAL_TP_SIZE = 0.5  # доля позиции для частичной фиксации (0-1)

# ==========================================
# 🔑 КЛЮЧИ (НЕ ТРОГАТЬ)
# ==========================================
TG_BOT_TOKEN = os.getenv("TG_BOT_TOKEN")
TG_CHAT_ID = os.getenv("TG_CHAT_ID")

if TESTNET_MODE:
    print(f"{Fore.YELLOW}🚧 ЗАГРУЗКА: TESTNET (SANDBOX){Style.RESET_ALL}")
    BYBIT_API_KEY = os.getenv("BYBIT_TESTNET_API_KEY")
    BYBIT_SECRET = os.getenv("BYBIT_TESTNET_SECRET")
    TRADES_FILE = "trades_testnet.csv"
else:
    print(f"{Fore.RED}🔥 ЗАГРУЗКА: MAINNET (REAL MARKET DATA){Style.RESET_ALL}")
    BYBIT_API_KEY = os.getenv("BYBIT_MAINNET_API_KEY")
    BYBIT_SECRET = os.getenv("BYBIT_MAINNET_SECRET")
    TRADES_FILE = "trades_paper_mainnet.csv"

# --- ТЕХНИЧЕСКИЕ ПАРАМЕТРЫ ---
DEPOSIT_PER_TRADE = float(os.getenv("DEPOSIT_PER_TRADE", "20.0"))
MAX_OPEN_POSITIONS = int(os.getenv("MAX_OPEN_POSITIONS", "10"))
LEVERAGE = int(os.getenv("LEVERAGE", "5"))
POLL_INTERVAL = float(os.getenv("POLL_INTERVAL", "2.0"))
TIMEFRAME = os.getenv("TIMEFRAME", "5m")
TREND_TIMEFRAME = os.getenv("TREND_TIMEFRAME", "1h")
LOOKBACK_CANDLES = int(os.getenv("LOOKBACK_CANDLES", "50"))
EMA_PERIOD = int(os.getenv("EMA_PERIOD", "200"))
COOLDOWN_MINUTES = int(os.getenv("COOLDOWN_MINUTES", "120"))
COOLDOWN_SECONDS = int(os.getenv("COOLDOWN_SECONDS", "0"))  # Внутри цикла анализов (анти-спам), 0 = без доп. кулдауна
SUPPLY_FILE = "supply_data.json"
# Игнор лист символов (можно задать через переменную окружения IGNORE_LIST через запятую)
# Символы из этого списка будут игнорироваться для ВСЕХ стратегий
_env_ignore_list = os.getenv("IGNORE_LIST")
if _env_ignore_list:
    IGNORE_LIST = [s.strip() for s in _env_ignore_list.split(",") if s.strip()]
else:
    IGNORE_LIST = [
        "USDC/USDT:USDT",  # Стабильная монета
        "BTC/USDT:USDT",  # Дорогие монеты (можно убрать, если хотите торговать)
        "ETH/USDT:USDT",  # Дорогие монеты (можно убрать, если хотите торговать)
    ]  # Значение по умолчанию
DB_FILE = os.getenv("DB_FILE", "bot_storage.sqlite")  # Хранилище сигналов/сделок/логов
PAPER_START_BALANCE = 100.0  # стартовый бумажный депозит (имитация баланса USDT)
POSITION_SIZE_PCT = 0.05  # 5% от equity в сделку (cap)
RISK_PER_TRADE_PCT = 0.01  # целевой риск по стопу, доля equity (1%)
MAX_TOTAL_RISK_PCT = 0.1  # суммарный риск по всем позициям (10% equity)
TRADING_FEE_RATE = 0.00055  # базовая спот-комиссия Bybit taker 0.055% (учёт в paper)
TAKER_FEE_RATE = TRADING_FEE_RATE  # alias для совместимости
SLIPPAGE_PCT = 0.02  # симуляция проскальзывания в %, каждая сторона
RESET_STATS_ON_START = env_flag("RESET_STATS_ON_START", False)  # полный сброс сигналов И сделок при запуске
CLEAR_SIGNALS_ON_START = env_flag(
    "CLEAR_SIGNALS_ON_START", True
)  # чистить только сигналы при запуске (сделки сохраняем для анализа); игнорируется если RESET_STATS_ON_START=1
USE_POSTGRES = env_flag("USE_POSTGRES", False)  # переключиться на PostgreSQL вместо SQLite
PG_DSN = os.getenv("PG_DSN")  # опционально явный DSN: postgres://user:pass@host:port/db
PG_HOST = os.getenv("PG_HOST", "localhost")
PG_PORT = int(os.getenv("PG_PORT", "5432"))
PG_USER = os.getenv("PG_USER", "")
PG_PASSWORD = os.getenv("PG_PASSWORD", "")
PG_DATABASE = os.getenv("PG_DATABASE", "crypto_hft")
PG_SSLMODE = os.getenv("PG_SSLMODE", "prefer")

# ==========================================
# 📡 WEBSOCKET ПАРАМЕТРЫ (v17)
# ==========================================
# Символы для подписки на WebSocket (используется только если AUTO_RANK_SYMBOLS=False)
# Можно задать через переменную окружения WEBSOCKET_SYMBOLS (через запятую)
_env_websocket_symbols = os.getenv("WEBSOCKET_SYMBOLS")
if _env_websocket_symbols:
    WEBSOCKET_SYMBOLS = [s.strip() for s in _env_websocket_symbols.split(",") if s.strip()]
else:
    WEBSOCKET_SYMBOLS = ["BTC/USDT:USDT", "ETH/USDT:USDT"]  # Значение по умолчанию

SLIDING_WINDOW_SECONDS = int(os.getenv("SLIDING_WINDOW_SECONDS", "60"))  # Размер окна для расчета объемов (секунды)
ZSCORE_WINDOW_SECONDS = int(os.getenv("ZSCORE_WINDOW_SECONDS", "300"))  # Размер окна для истории Z-Score (секунды)
ZSCORE_THRESHOLD = float(os.getenv("ZSCORE_THRESHOLD", "3.0"))  # Порог Z-Score для сигнала
WEBSOCKET_RECONNECT_DELAY = int(os.getenv("WEBSOCKET_RECONNECT_DELAY", "5"))  # Задержка переподключения (секунды)

# Автоматическое ранжирование символов
AUTO_RANK_SYMBOLS = env_flag("AUTO_RANK_SYMBOLS", False)  # Включить авторанжирование символов
AUTO_RANK_INTERVAL_MINUTES = int(os.getenv("AUTO_RANK_INTERVAL_MINUTES", "30"))  # Интервал обновления ранга (минуты)
AUTO_RANK_TOP_N = int(os.getenv("AUTO_RANK_TOP_N", "20"))  # Количество топовых символов для подписки
AUTO_RANK_MIN_VOLUME_USDT = float(
    os.getenv("AUTO_RANK_MIN_VOLUME_USDT", "1000000")
)  # Минимальный объем для включения в ранжирование

# ==========================================
# 📊 MARKET REGIME DETECTION (Phase 1)
# ==========================================
MARKET_REGIME_ENABLED = env_flag("MARKET_REGIME_ENABLED", True)  # Включить определение режима рынка
TREND_RSI_LIMIT_LOOSE = float(os.getenv("TREND_RSI_LIMIT_LOOSE", "75"))  # RSI лимит для сильного тренда
FLAT_RSI_LIMIT_STRICT = float(os.getenv("FLAT_RSI_LIMIT_STRICT", "65"))  # RSI лимит для флэта
HIGH_VOL_ATR_MULTIPLIER = float(os.getenv("HIGH_VOL_ATR_MULTIPLIER", "3.0"))  # ATR multiplier для высокой волатильности
LOW_VOL_ATR_MULTIPLIER = float(os.getenv("LOW_VOL_ATR_MULTIPLIER", "2.0"))  # ATR multiplier для низкой волатильности

# ==========================================
# 📈 MULTI-TIMEFRAME FILTERS (Phase 1)
# ==========================================
CHECK_DAILY_TREND = env_flag("CHECK_DAILY_TREND", True)  # Проверять дневной тренд
CHECK_4H_TREND = env_flag("CHECK_4H_TREND", True)  # Проверять 4h тренд
REJECT_AGAINST_DAILY_TREND = env_flag("REJECT_AGAINST_DAILY_TREND", True)  # Отклонять сигналы против дневного тренда
MTF_CACHE_TTL_SECONDS = int(os.getenv("MTF_CACHE_TTL_SECONDS", "30"))  # TTL кеша мульти-ТФ данных (секунды)

# ==========================================
# 📊 VOLUME SPIKE CLUSTERING (Phase 1)
# ==========================================
SPIKE_CLUSTER_ENABLED = env_flag("SPIKE_CLUSTER_ENABLED", True)  # Включить кластеризацию всплесков
SPIKE_CLUSTER_MIN_SPIKES = int(os.getenv("SPIKE_CLUSTER_MIN_SPIKES", "2"))  # Минимум всплесков для кластера
SPIKE_CLUSTER_WINDOW_SECONDS = int(
    os.getenv("SPIKE_CLUSTER_WINDOW_SECONDS", "300")
)  # Окно кластеризации (секунды, 5 минут)
SPIKE_WITH_OBI_IMPROVEMENT_ENABLED = env_flag(
    "SPIKE_WITH_OBI_IMPROVEMENT_ENABLED", True
)  # Разрешить одиночный всплеск при улучшении OBI

# ==========================================
# 🎯 ENTRY OPTIMIZATION (Phase 2)
# ==========================================
PULLBACK_ENTRY_ENABLED = env_flag("PULLBACK_ENTRY_ENABLED", True)  # Включить режим ожидания pullback
PULLBACK_TIMEFRAME = os.getenv("PULLBACK_TIMEFRAME", "1m")  # Таймфрейм для pullback (1m или 3m)
PULLBACK_EMA_PERIOD = int(os.getenv("PULLBACK_EMA_PERIOD", "20"))  # Период EMA для pullback
PULLBACK_TIMEOUT_SECONDS = int(
    os.getenv("PULLBACK_TIMEOUT_SECONDS", "60")
)  # Максимальное время ожидания pullback (секунды)
PULLBACK_MAX_DISTANCE_PCT = float(
    os.getenv("PULLBACK_MAX_DISTANCE_PCT", "0.5")
)  # Максимальное расстояние от EMA для входа (%)
ENTRY_QUALITY_THRESHOLD = float(os.getenv("ENTRY_QUALITY_THRESHOLD", "0.7"))  # Минимальное качество входа (0-1)
ENTRY_QUALITY_STAKE_REDUCTION = env_flag(
    "ENTRY_QUALITY_STAKE_REDUCTION", True
)  # Уменьшать stake при плохом качестве входа

# ==========================================
# 📐 STRUCTURAL TP/SL (Phase 2)
# ==========================================
STRUCTURAL_PLAN_ENABLED = env_flag("STRUCTURAL_PLAN_ENABLED", True)  # Использовать структурный план вместо ATR
STRUCTURAL_PLAN_MODE = os.getenv("STRUCTURAL_PLAN_MODE", "hybrid")  # Режим плана: 'atr', 'structural', 'hybrid'
SWING_LOOKBACK = int(os.getenv("SWING_LOOKBACK", "50"))  # Количество свечей для поиска swing levels
SWING_PERIOD = int(os.getenv("SWING_PERIOD", "3"))  # Период для определения swing (3 свечи)
VOLUME_LEVELS_COUNT = int(os.getenv("VOLUME_LEVELS_COUNT", "5"))  # Количество уровней объема для анализа
MIN_STRUCTURAL_RR = float(os.getenv("MIN_STRUCTURAL_RR", "1.5"))  # Минимальный R:R для структурного плана
RECENT_EXTREMES_LOOKBACK = int(os.getenv("RECENT_EXTREMES_LOOKBACK", "20"))  # Количество свечей для recent high/low

# ==========================================
# 🎯 MULTI-TP EXIT (Phase 2)
# ==========================================
MULTI_TP_ENABLED = env_flag("MULTI_TP_ENABLED", True)  # Включить многоступенчатый выход
TP1_SIZE = float(os.getenv("TP1_SIZE", "0.5"))  # Доля позиции для TP1 (50%)
TP2_SIZE = float(os.getenv("TP2_SIZE", "0.5"))  # Доля позиции для TP2 (50% от остатка после TP1)
TP1_ATR_MULTIPLIER = float(os.getenv("TP1_ATR_MULTIPLIER", "1.5"))  # Множитель ATR для TP1
TP2_ATR_MULTIPLIER = float(os.getenv("TP2_ATR_MULTIPLIER", "2.5"))  # Множитель ATR для TP2
SL_AFTER_TP1_PCT = float(os.getenv("SL_AFTER_TP1_PCT", "0.3"))  # Процент прибыли для SL после TP1 (от entry)

# ==========================================
# 🔧 FILTER CALIBRATION (Phase 1-2)
# ==========================================
# Flat Mode (Phase 1-2 Calibration)
FLAT_MODE_ENABLED = env_flag("FLAT_MODE_ENABLED", True)  # Включить специальную логику для флэта
FLAT_ZSCORE_THRESHOLD = float(os.getenv("FLAT_ZSCORE_THRESHOLD", "4.0"))  # Порог Z-Score для флэта
FLAT_OBI_THRESHOLD = float(os.getenv("FLAT_OBI_THRESHOLD", "1.0"))  # Минимальный OBI для флэта
FLAT_RSI_LIMIT = float(os.getenv("FLAT_RSI_LIMIT", "75"))  # RSI лимит для флэта
FLAT_IGNORE_TREND_CHECK = env_flag("FLAT_IGNORE_TREND_CHECK", True)  # Игнорировать проверку тренда во флэте

# Pullback Bypass (Phase 2 Calibration)
EXTREME_ZSCORE_THRESHOLD = float(os.getenv("EXTREME_ZSCORE_THRESHOLD", "5.0"))  # Порог для bypass pullback
PULLBACK_BYPASS_ENABLED = env_flag("PULLBACK_BYPASS_ENABLED", True)  # Включить bypass для экстремальных сигналов

# Adaptive Spike Clustering (Phase 1 Calibration)
SPIKE_CLUSTER_ZSCORE_BYPASS = float(os.getenv("SPIKE_CLUSTER_ZSCORE_BYPASS", "4.5"))  # Порог для bypass кластеризации
SPIKE_CLUSTER_ADAPTIVE = env_flag("SPIKE_CLUSTER_ADAPTIVE", True)  # Включить адаптивную кластеризацию

# Daily Trend Check (Phase 1 Calibration)
DAILY_TREND_BYPASS_ZSCORE = float(
    os.getenv("DAILY_TREND_BYPASS_ZSCORE", "4.0")
)  # Порог для bypass проверки дневного тренда
DAILY_TREND_WARN_ONLY = env_flag("DAILY_TREND_WARN_ONLY", False)  # Только предупреждать вместо отклонения

# Z-Score Improvements (Phase 1 Calibration)
ZSCORE_ADAPTIVE_WINDOW = env_flag("ZSCORE_ADAPTIVE_WINDOW", True)  # Включить адаптивное окно
ZSCORE_LOW_VOLUME_THRESHOLD = float(os.getenv("ZSCORE_LOW_VOLUME_THRESHOLD", "1000"))  # Порог низкого объема (USDT)
ZSCORE_USE_MEDIAN = env_flag("ZSCORE_USE_MEDIAN", False)  # Использовать медиану вместо среднего

# ==========================================
# 🎯 MULTI-STRATEGY MODE (Phase 3)
# ==========================================
# Режим работы стратегий
ACTIVE_STRATEGY = os.getenv("ACTIVE_STRATEGY", "range")  # 'spike', 'range', 'mean_reversion', 'micro_trend'

# Range Trading Strategy
RANGE_TRADING_ENABLED = env_flag("RANGE_TRADING_ENABLED", True)  # Включить Range Trading
RANGE_LOOKBACK = int(os.getenv("RANGE_LOOKBACK", "50"))  # Количество свечей для определения диапазона
RANGE_MIN_WIDTH_PCT = float(os.getenv("RANGE_MIN_WIDTH_PCT", "0.4"))  # Минимальная ширина диапазона в %
# Окно входа у границы. 0.1% было слишком узко (not_near_boundary), 0.4% — слишком
# широко: вход далеко от границы → до противоположной цели близко → R:R<1.
# 0.25% — вход реально у края, чтобы до цели оставалась большая часть диапазона.
RANGE_ENTRY_DISTANCE_PCT = float(os.getenv("RANGE_ENTRY_DISTANCE_PCT", "0.25"))  # Расстояние от границы для входа в %
RANGE_MIN_RR = float(os.getenv("RANGE_MIN_RR", "1.2"))  # Минимальный R:R для Range Trading (по границе диапазона)

# Range Trading Improvements
RANGE_USE_PARTIAL_TP = env_flag("RANGE_USE_PARTIAL_TP", True)  # Включить частичную фиксацию (TP1/TP2)
RANGE_TP1_PCT = float(os.getenv("RANGE_TP1_PCT", "0.5"))  # TP1 на 50% ширины канала (Mid-Range)
RANGE_TP1_SIZE = float(os.getenv("RANGE_TP1_SIZE", "0.5"))  # Закрыть 50% объема на TP1
RANGE_TP2_DIST = float(os.getenv("RANGE_TP2_DIST", "0.95"))  # TP2 на 95% ширины (отступ от границы)

# SFP выключен по умолчанию: обязательный ложный пробой был двойной блокировкой
# поверх «цена у границы» и резал почти все сигналы. Вход у структурной границы
# диапазона сам по себе валидный сетап. Можно вернуть как БОНУС к размеру позиции.
RANGE_USE_SFP = env_flag("RANGE_USE_SFP", False)  # Ждать ложного пробоя перед входом (Swing Failure Pattern)
RANGE_SFP_LOOKBACK = int(os.getenv("RANGE_SFP_LOOKBACK", "3"))  # Сколько свечей ждать возврата цены

RANGE_MAX_HOLD_TIME = int(os.getenv("RANGE_MAX_HOLD_TIME", "30"))  # Минут до принудительного закрытия (Time-based exit)

# Трейлинг остатка после TP1 (range). Раньше после TP1 SL жёстко вставал в
# sl_after_tp1 (≈безубыток), и любой микрооткат выбивал остаток «в ноль» → это
# записывалось как LOSS, хотя половина уже взята в плюс на TP1. Теперь остаток
# ведёт трейлинг-стопом за ценой и фиксирует часть хода на откате.
# Масштаб — под короткие range-движения (десятые доли %), а не общий TRAIL_AFTER_PCT=1.5.
RANGE_TP1_TRAIL_ENABLED = env_flag("RANGE_TP1_TRAIL_ENABLED", True)  # трейлить остаток после TP1
RANGE_TP1_TRAIL_AFTER_PCT = float(
    os.getenv("RANGE_TP1_TRAIL_AFTER_PCT", "0.3")
)  # прибыль от входа, после которой трейл двигает SL, %
RANGE_TP1_TRAIL_OFFSET_PCT = float(os.getenv("RANGE_TP1_TRAIL_OFFSET_PCT", "0.15"))  # отступ трейл-стопа от пика, %

# Range Trading Rework (2026-07)
RANGE_ENTRY_OFFSET_PCT = float(
    os.getenv("RANGE_ENTRY_OFFSET_PCT", "0.05")
)  # отступ входа внутрь диапазона от границы, %
# SL floor 0.35%: широкий SL 0.7% давал R:R<1 (риск≈награда до границы) — главная
# причина убыточности. Раньше это маскировалось растянутым TP1, но растяжка была
# багом и убрана; теперь R:R честный по границе, поэтому SL сужен. Привязка к ATR
# (mult 0.6) сохраняет более широкий стоп на волатильных монетах автоматически;
# min_sl_pct — только пол для тихих. R:R теперь чинится геометрией, а не костылём.
RANGE_MIN_SL_PCT = float(os.getenv("RANGE_MIN_SL_PCT", "0.35"))  # минимальная дистанция SL от входа, %
RANGE_SL_ATR_MULT = float(os.getenv("RANGE_SL_ATR_MULT", "0.6"))  # множитель ATR для минимума SL
# FLAT-требование снято как хард-блок: нужен был FLAT одновременно на 1h И 4h —
# в крипте это редкость, отсекало большинство. Диапазон и так проверяется
# структурно (реальные swing-уровни с обеих сторон), этого достаточно.
RANGE_REQUIRE_FLAT = env_flag("RANGE_REQUIRE_FLAT", False)  # требовать FLAT-режим для входа

# Mean Reversion Strategy
MEAN_REVERSION_ENABLED = env_flag("MEAN_REVERSION_ENABLED", True)  # Включить Mean Reversion
MEAN_REVERSION_LOOKBACK = int(os.getenv("MEAN_REVERSION_LOOKBACK", "20"))  # Количество свечей для расчета среднего
MEAN_REVERSION_DEVIATION = float(os.getenv("MEAN_REVERSION_DEVIATION", "2.0"))  # Стандартных отклонений для входа
MEAN_REVERSION_MIN_RR = float(os.getenv("MEAN_REVERSION_MIN_RR", "1.2"))  # Минимальный R:R для Mean Reversion
MEAN_REVERSION_MAX_RSI = float(
    os.getenv("MEAN_REVERSION_MAX_RSI", "75")
)  # Максимальный RSI для входа (перекупленность)
MEAN_REVERSION_MIN_RSI = float(os.getenv("MEAN_REVERSION_MIN_RSI", "25"))  # Минимальный RSI для входа (перепроданность)
MEAN_REVERSION_ATR_MULTIPLIER = float(os.getenv("MEAN_REVERSION_ATR_MULTIPLIER", "1.5"))  # Множитель ATR для SL

# Micro-Trend Strategy
MICRO_TREND_ENABLED = env_flag("MICRO_TREND_ENABLED", True)  # Включить Micro-Trend
MICRO_TREND_TIMEFRAME = os.getenv("MICRO_TREND_TIMEFRAME", "1m")  # Таймфрейм для микро-трендов
MICRO_TREND_EMA_FAST = int(os.getenv("MICRO_TREND_EMA_FAST", "9"))  # Период быстрой EMA
MICRO_TREND_EMA_SLOW = int(os.getenv("MICRO_TREND_EMA_SLOW", "21"))  # Период медленной EMA
MICRO_TREND_MIN_VOLUME_RATIO = float(
    os.getenv("MICRO_TREND_MIN_VOLUME_RATIO", "1.2")
)  # Объем выше среднего (коэффициент)
MICRO_TREND_ATR_MULTIPLIER = float(os.getenv("MICRO_TREND_ATR_MULTIPLIER", "1.5"))  # Множитель ATR для TP/SL
