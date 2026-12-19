"""Download closed candle history from MEXC into a separate SQLite file for backtests.

    python -m backtest.fetch_history --days 730 --min-turnover 2000000

Resumable: each symbol/timeframe continues from its last stored candle.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import time

import aiohttp

from app import db
from app.config import TIMEFRAME_SECONDS, load_settings
from app.exchanges.mexc import MexcClient
from app.logging_setup import setup_logging

logger = logging.getLogger("fetch_history")
CHUNK = 1000  # candles per request (MEXC returns up to about 2000)


async def fetch_symbol(client, conn, symbol, tf, since, now) -> int:
    step = TIMEFRAME_SECONDS[tf]
    last = db.last_candle_time(conn, symbol, tf)
    start = last if last is not None else since
    total = 0
    while start < now - step:
        end = min(start + CHUNK * step, int(now))
        df = await client.klines(symbol, tf, start=start, end=end, now=now)
        if not df.empty:
            total += db.save_candles(conn, symbol, tf, df)
        start = end
    return total


async def main(days: int, min_turnover: float, timeframes: list[str], db_path: str) -> None:
    settings = load_settings()
    conn = db.connect(db_path)
    db.init_db(conn)
    now = time.time()
    since = int(now) - days * 86400
    async with aiohttp.ClientSession(trust_env=True) as session:
        client = MexcClient(session, settings.mexc_base_url,
                            settings.mexc_requests_per_second, settings.mexc_max_concurrency)
        contracts, tickers = await asyncio.gather(client.usdt_perpetuals(), client.tickers())
        rows = []
        for c in contracts:
            t = tickers.get(c.symbol)
            turnover = t.turnover_24h if t else 0.0
            active = turnover >= min_turnover or c.symbol in settings.core_symbols
            rows.append(db.SymbolInfo(c.symbol, c.base, c.quote, turnover, t.last_price if t else None, active))
        db.upsert_symbols(conn, rows)
        symbols = db.active_symbols(conn)
        logger.info("Fetching %s for %d symbols, %d days", timeframes, len(symbols), days)

        for tf in timeframes:
            done = 0

            async def one(sym):
                nonlocal done
                try:
                    n = await fetch_symbol(client, conn, sym, tf, since, now)
                except Exception as e:
                    logger.warning("%s %s failed: %s", sym, tf, e)
                    return
                done += 1
                if done % 20 == 0:
                    logger.info("%s: %d/%d symbols", tf, done, len(symbols))

            await asyncio.gather(*(one(s) for s in symbols))
            n = conn.execute("SELECT COUNT(*) FROM candles WHERE timeframe = ?", (tf,)).fetchone()[0]
            logger.info("%s done: %d candles stored", tf, n)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--days", type=int, default=730)
    p.add_argument("--min-turnover", type=float, default=2_000_000)
    p.add_argument("--timeframes", default="4h,1d,1h")
    p.add_argument("--db", default="data/history.db")
    a = p.parse_args()
    setup_logging("INFO")
    asyncio.run(main(a.days, a.min_turnover, a.timeframes.split(","), a.db))
