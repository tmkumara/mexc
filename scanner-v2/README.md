# MEXC Market Intelligence Scanner

**Code → AI review → Telegram (staged):** [operator guide](docs/CODE_REVIEW.md).
A fresh scanner plan plus an explicit approval is required in this mode. It
replaces rather than supplements direct/AI-authored alerts; install alone does not activate it.

A lightweight Python platform for continuous cryptocurrency market
analysis using free MEXC perpetual futures market data.

## Core Capabilities

- Dynamic full crypto market screening
- Mandatory BTC market context
- Wilder RSI 14 and market-wide RSI heatmap
- Multi-scale market structure, BOS and CHoCH
- Fifteen chart pattern contexts
- Explainable LONG, SHORT and WATCH candidate ranking
- Persistent SQLite candidate tracking
- Hypothetical price projections and outcome evaluation
- Secure, responsive trading dashboard
- Telegram lifecycle notifications
- Historical replay and algorithm validation

## Technology

Python 3.12, FastAPI, asyncio, HTTPX, WebSockets, SQLite,
NumPy, Pandas and TradingView Lightweight Charts.

## Development Status

Master planning is approved.
Implementation is in PHASE-00.

## Local Environment

    python -m venv .venv

Windows interpreter:

    .\.venv\Scripts\python.exe --version

Application startup commands will be documented after implementation.

## Documentation

Start with docs/PROJECT_STATUS.md and docs/MASTER_PLAN.md.
Mandatory development rules are defined in AGENTS.md.

## Disclaimer

Research and market intelligence only.
Scores are not probabilities of profit.
Price projections are hypothetical scenarios.
No automatic trading or order execution.

## Local foundation setup

From the repository root using Python 3.12 on Windows:

    py -3.12 -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements-dev-windows.txt
    .\.venv\Scripts\python.exe -m pip install --no-build-isolation -e ".[dev]"
    .\.venv\Scripts\python.exe -m pytest -q
    .\.venv\Scripts\python.exe -m mexc_scanner check-config

The start and health commands currently verify initialization only. No market scanner runtime is implemented. The dependency snapshot is Windows-specific, not a cross-platform lock.

## Direct Telegram confirmations

See [rule-confirmed 15M alerts for preplanned 4H research setups](docs/DIRECT_TELEGRAM.md).

## V2.2 pending setups

See the [pending setup architecture and operations guide](docs/PENDING_V22.md) and the [scheduler prompt](docs/SCHEDULER_V22.md).
