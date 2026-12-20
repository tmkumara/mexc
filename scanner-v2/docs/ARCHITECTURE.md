# Architecture

Python 3.12 modular monolith: FastAPI, HTTPX, websockets, asyncio, NumPy, Pandas for research, aiosqlite WAL, YAML/Pydantic, vanilla JS/CSS/HTML and Lightweight Charts, pytest, structured logs, systemd/Nginx. No Redis/Kafka/Postgres/Docker/Kubernetes initially.

Packages: config, core, exchange, market_data, universe, indicators, market_context, structure, patterns, ranking, candidates, projections, signals, storage, scheduler, backtesting, notifications, api, monitoring. CLI start/check-config/health/sync-market/scan/backfill/backtest/backup/migrate. Bounded queues, serialized batch DB writer, CPU analysis outside event loop.

REST https://api.mexc.com: discovery hourly, full ticker reconcile 60s, history/backfill. WS wss://contract.mexc.com/edge: sub.tickers initial snapshot then partial updates; sub.ticker qualified candidates; sub.kline Hour4 selected candidates. Merge per symbol/field timestamps. Heartbeat 15s, reconnect 1-60s, resubscribe/reconcile. All-market WS lacks holdVol/bid1/ask1/funding; REST or individual ticker supplies them. No raw message persistence.

OI estimate holdVol * contractSize * lastPrice; spread (ask-bid)/mid*100. Use contract quantity change for participation. Candle FORMING -> PENDING_VERIFICATION -> CONFIRMED -> ANALYZED. UTC closes 00/04/08/12/16/20; begin after 30s, REST verify, retry gaps, idempotent. BTC first. Stale BTC suspends new qualification. Restore candidates/checkpoints and replay missing candles chronologically.

Priority OI snapshots 5min; full universe snapshots 4H. Exact full-market 5min retention scope requires reconciliation before implementation. Dashboard throttled, health 30s, daily backup/retention. Local research separate from VPS.

<!-- planning-supplement-v1 -->
## Repository and runtime boundaries
Use src/mexc_scanner with main.py, cli.py and __main__.py; config/, tests/, research/, web/, scripts/, docs/, pyproject.toml and .env.example. Exchange adapters normalize external payloads; market_data owns reconciliation; indicators and detectors are pure chronological computations; ranking consumes evidence; candidates/signals own lifecycle; storage owns transactions; API and notifications consume persisted state. Scheduler coordinates BTC-first analysis. Keep research DB and CPU-heavy replay off shared VPS. Bounded queues prioritize confirmed candles over live display updates. Low disk degrades service safely; SQLite busy retries bounded. Restore checkpoints before resuming live qualification.
