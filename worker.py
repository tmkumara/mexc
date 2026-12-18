"""Worker process: collects data on candle closes.

Each cycle: refresh the coin universe, collect closed 1h / 4h / 1D candles,
run the RSI heatmap, check strong 1h moves, and on 4h closes compute the
market regime and scan every liquid coin for patterns near their trigger or
breaking out. New alerts go to Telegram with a chart image (when a token is
set) and stay in the database for the dashboard.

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
from app import regime as regime_mod
from app import telegram
from app.alerts import dispatch
from app.alerts import patterns as pattern_alerts
from app.scanner import heatmap_job

logger = logging.getLogger("worker")

# Daily candles only need a short history for the higher-timeframe trend.
HISTORY = {"1h": 300, "4h": None, "1d": 250}


async def run_cycle(client, conn, settings, timeframes=("4h", "1h", "1d"), sender=None) -> None:
    symbols = await refresh_universe(client, conn, settings)
    for tf in timeframes:
        await collect_candles(client, conn, symbols, tf, HISTORY[tf] or settings.candle_history)
    heatmap_job.run(conn, symbols, tuple(timeframes), settings)
    if "1h" in timeframes:
        pattern_alerts.scan_moves(conn, symbols, "1h")
    if "4h" in timeframes:
        reg = regime_mod.compute(conn, symbols)
        logger.info("Regime: %s", reg)
        # Every liquid coin is scanned; the user verifies alerts on the chart.
        pattern_alerts.scan(conn, symbols, reg, "4h", settings.candle_history)
    await dispatch.send_pending(conn, sender)


def make_sender(session, settings):
    if not (settings.telegram_token and settings.telegram_chat_id):
        return None

    async def send(png: bytes, caption: str) -> None:
        await telegram.send_photo(session, settings.telegram_token, settings.telegram_chat_id, png, caption)
    return send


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
        sender = make_sender(session, settings)
        await run_cycle(client, conn, settings, sender=sender)
        if once:
            return

        async def job(tfs):
            try:
                await run_cycle(client, conn, settings, tfs, sender=sender)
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
