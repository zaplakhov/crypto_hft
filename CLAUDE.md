# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Crypro HFT — asyncio-based HFT scalper trading USDT-perpetuals on Bybit. Detects volume/price
spikes (Z-Score), analyzes microstructure (order book imbalance, spread), and executes paper or
real trades with risk management + Telegram control. Hybrid REST (v16, legacy) / WebSocket (v17,
20-50ms latency) architecture. Multi-strategy mode (Phase 3).

Full details, all env vars, and filter calibration: @README.md
Module-by-module architecture breakdown: @docs/ARCHITECTURE.md
Deployment (systemd, troubleshooting): @docs/DEPLOYMENT.md
Trading-quality roadmap (partially implemented — see Phase markers in README): @docs/ROADMAP.md

## Structure (Clean Architecture)

- `main.py` — entry point. `config.py` — all configuration via env vars with defaults.
- `core/` — `engine.py` (REST/WebSocket event loop), `execution.py` (paper/real order execution),
  `risk_manager.py`, `logger.py`.
- `data/` — `feed.py` (Bybit WebSocket client), `orderbook.py` (local order book/OBI), `sliding_window.py`.
- `strategies/` — `base_strategy.py` (ABC), `strategy_router.py`, plus strategies: `spike_strategy.py`
  (original, volume spikes), `range_trading.py` (default since v17.3+), `mean_reversion.py`,
  `micro_trend.py`. Supporting analysis: `market_regime.py`, `structural_levels.py`,
  `entry_optimizer.py`, `analyzer.py`, `volume_spike.py`, `signals.py`.
- `telegram/bot_service.py` — bot control and notifications.
- `tools/` — `backtest.py`, `export_db.py`, `fetch_history.py`, `migrate_sqlite_to_pg.py`, etc.
- `storage.py` / `storage_pg.py` — SQLite / PostgreSQL backends, same interface.

## Critical gotcha: real money vs paper/testnet

In `config.py`: `TESTNET_MODE` (default `False` = **mainnet**) and `PAPER_TRADING` (default `True`
= simulated, no real orders). Real trades on real mainnet money only happen when
`TESTNET_MODE=False` AND `PAPER_TRADING=False`. Never flip `PAPER_TRADING` to `False` in code,
examples, or suggestions without the user explicitly confirming they want live trading.

## Bybit skill: no live orders while testing

The vendored `bybit-trading` skill (`.claude/skills/bybit-trading/`) can place **real
mainnet orders**. It is installed for future live trading, but we are currently in
paper/testing mode. Barrier rules — follow strictly:

- **While `config.PAPER_TRADING` is `True` (the current, default state): do NOT execute
  any mainnet write operation via the skill** (place/cancel/amend order, set leverage,
  transfer, withdraw, convert, staking, etc.). Read-only market/account queries are fine.
- If you need the skill's write path for debugging, use **Testnet only** (`BYBIT_ENV=testnet`)
  — no real funds. Never switch it to mainnet writes on your own initiative.
- Executing real mainnet orders is allowed ONLY after the user has explicitly turned off
  paper mode AND confirmed live trading in that same request. Treat it like flipping
  `PAPER_TRADING=False`: never do it proactively.
- The skill's own mainnet-write CONFIRM card is a second safety layer, not a replacement
  for this rule — the rule above wins if they ever conflict.

## Tests

All test files under `tests/` use `unittest.TestCase`, run through pytest:

```
python -m pytest tests/
```

## Linting

Ruff is configured in `pyproject.toml` (lint + format). Run `ruff check .` and `ruff format .`
before considering Python changes done.

## Git

Only `main` is active. The `old_crypto_hft` branch is an abandoned snapshot (last commit
2025-11-25, 86 commits behind `main`) — ignore it.

Do NOT add a `Co-Authored-By: Claude ...` trailer (or any Claude/Anthropic co-author line)
to commit messages in this repo. Keep commit messages clean of AI attribution.
