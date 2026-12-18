"""Worker process: collects data on candle closes.

Each cycle: refresh the coin universe, collect closed 1h / 4h / 1D candles,
then run the RSI heatmap (and on 4h closes the watchlist + market breadth
and the pattern engine on watchlist coins).
Later phases plug the pattern engine, market gate and Telegram into the same
schedule.

    python worker.py          # run forever on the schedule
    python worker.py --once   # one universe refresh + one collection, then exit
"""

from __future__ import annotations

import argparse
import asyncio
import logging

import aiohttp
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from app import db
from app.collectors.candles import collect_candles, refresh_universe
from app.config import load_settings
from app.exchanges.mexc import MexcClient
from app.logging_setup import setup_logging
from app.patterns import store as pattern_store
from app.scanner import heatmap_job, watchlist

logger = logging.getLogger("worker")

# Daily candles only need a short history for the higher-timeframe trend.
HISTORY = {"1h": 300, "4h": None, "1d": 250}


async def run_cycle(client, conn, settings, timeframes=("4h", "1h", "1d")) -> None:
    symbols = await refresh_universe(client, conn, settings)
    for tf in timeframes:
        await collect_candles(client, conn, symbols, tf, HISTORY[tf] or settings.candle_history)
    heatmap_job.run(conn, symbols, tuple(timeframes), settings)
    if "4h" in timeframes:
        targets = watchlist.scan_targets(conn, settings)
        pattern_store.scan(conn, targets, "4h", settings.candle_history)


async def main(once: bool) -> None:
    settings = load_settings()
    setup_logging(settings.log_level)
    conn = db.connect(settings.db_path)
    db.init_db(conn)

    async with aiohttp.ClientSession(trust_env=True) as session:
        client = MexcClient(
            session,
            base_url=settings.mexc_base_url,
            requests_per_second=settings.mexc_requests_per_second,
            max_concurrency=settings.mexc_max_concurrency,
        )
        await run_cycle(client, conn, settings)
        if once:
            return

        async def job(tfs):
            try:
                await run_cycle(client, conn, settings, tfs)
            except Exception:
                logger.exception("cycle %s failed", tfs)

        sched = AsyncIOScheduler(timezone="UTC")
        # 1 minute after each close so MEXC has finalised the candle.
        sched.add_job(job, CronTrigger(minute=1, hour="0,4,8,12,16,20"), args=[("4h", "1h", "1d")],
                      id="close_4h", max_instances=1, coalesce=True)
        sched.add_job(job, CronTrigger(minute=1, hour="1-3,5-7,9-11,13-15,17-19,21-23"), args=[("1h",)],
                      id="close_1h", max_instances=1, coalesce=True)
        sched.start()
        logger.info("Worker running")
        await asyncio.Event().wait()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--once", action="store_true")
    asyncio.run(main(p.parse_args().once))
