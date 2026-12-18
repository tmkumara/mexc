# CLAUDE.md

Redesign branch: a from-scratch 4h chart-pattern signal bot. The old live bot
lives on `main`; do not merge this branch into `main` until the user says so.

- Python 3.12+, asyncio + aiohttp, SQLite (WAL) via the stdlib, APScheduler, pytest.
- Only free data sources. No CoinGlass or other paid APIs; the RSI heatmap is computed
  in-house from exchange candles.
- Only closed candles are stored or analysed (`parse_klines` drops the forming one).
- Times are UTC epoch seconds everywhere in the database.
- Tests must not need the network: use `tests/fakes.py` (`FakeMexc`).
- Run `python -m pytest` before every commit.
- The plan with all phases and rules is the "MEXC pattern bot redesign plan" doc
  linked in the project thread.
