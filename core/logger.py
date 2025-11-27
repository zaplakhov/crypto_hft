"""
Логирование с временными метками и цветным выводом.
"""
import os
import re
from datetime import datetime
from colorama import Fore, Style, init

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
    """Print with timestamp prefix, preserving ANSI colors."""
    timestamp = datetime.now().strftime("%b %d %H:%M:%S")
    prefix = f"[{timestamp}]"
    if args and isinstance(args[0], str):
        m = ANSI_PREFIX_RE.search(args[0])
        if m:
            color = m.group(1)
            prefix = f"{color}{prefix}{Style.RESET_ALL}"
    _builtin_print(prefix, *args, **kwargs)

# Override builtin print
print = ts_print

