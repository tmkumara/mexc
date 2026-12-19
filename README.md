# MEXC pattern signals (redesign)

From-scratch rebuild of the MEXC signal bot. It finds classic chart patterns
(double top/bottom, head and shoulders, wedges, rectangles, pennants) on 4h
candles, picks coins with its own RSI heatmap scanner, checks every signal
against BTC and the whole market, and sends confirmed signals to Telegram.
A plain-HTML dashboard (CoinGlass style) comes in later phases.

Free data only: MEXC public futures API (no key), plus free public sources
for market data and news in later phases.

## Status

| Phase | What | State |
| --- | --- | --- |
| 1 | Foundation: config, SQLite schema, MEXC client, candle collector | done |
| 2 | RSI heatmap scanner + watchlist | next |
| 3 | Pattern engine (10 patterns) | |
| 4 | Market and BTC gate | |
| 5 | Backtest | |
| 6 | Signals + Telegram | |
| 7-8 | HTML dashboard | |
| 9 | Deploy | |

## Layout

```
worker.py                  scheduler: runs collection on 1h / 4h closes
app/config.py              settings from .env
app/db.py                  SQLite schema (WAL) and helpers
app/exchanges/mexc.py      async MEXC public API client, rate limited
app/collectors/candles.py  coin universe + closed-candle collection
tests/                     pytest suite (no network needed)
```

## Run

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # fill in values
python -m pytest              # tests
python worker.py --once       # one universe refresh + candle backfill
python worker.py              # run on schedule (UTC)
```

The worker keeps the newest 300 closed 4h candles, 300 1h candles and 250
daily candles for every USDT perpetual with 24h turnover at or above
`MIN_TURNOVER_24H_USDT` (BTC and ETH always included). The forming candle is
never stored.
