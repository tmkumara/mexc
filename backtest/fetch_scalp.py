"""Download 5m and 15m candles for a fixed list of liquid crypto perps.

    python -m backtest.fetch_scalp --days 180   ->  data/scalp.db
"""

import argparse
import asyncio
import time

import aiohttp

from app import db
from app.config import load_settings
from app.exchanges.mexc import MexcClient
from backtest.fetch_history import fetch_symbol

COINS = ["BTC", "ETH", "SOL", "XRP", "DOGE", "BNB", "ADA", "LINK", "AVAX", "LTC", "TRX", "SUI", "HYPE",
         "PEPE", "ZEC", "ENA", "WIF", "TON", "DOT", "BCH"]


async def main(days, tfs, path):
    s = load_settings()
    conn = db.connect(path)
    db.init_db(conn)
    now = time.time()
    since = int(now) - days * 86400
    async with aiohttp.ClientSession(trust_env=True) as session:
        client = MexcClient(session, s.mexc_base_url, s.mexc_requests_per_second, s.mexc_max_concurrency)
        for tf in tfs:
            async def one(c):
                try:
                    await fetch_symbol(client, conn, f"{c}_USDT", tf, since, now)
                except Exception as e:
                    print(c, tf, "failed:", e)
            await asyncio.gather(*(one(c) for c in COINS))
            print(tf, conn.execute("SELECT COUNT(*) FROM candles WHERE timeframe=?", (tf,)).fetchone()[0])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--days", type=int, default=180)
    p.add_argument("--timeframes", default="15m,5m")
    p.add_argument("--db", default="data/scalp.db")
    a = p.parse_args()
    asyncio.run(main(a.days, a.timeframes.split(","), a.db))
