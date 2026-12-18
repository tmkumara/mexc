"""Runs the RSI heatmap after each candle collection and stores the results."""

from __future__ import annotations

import json
import logging
import sqlite3
from dataclasses import asdict

from app import db
from app.config import Settings
from app.scanner import rsi, watchlist

logger = logging.getLogger(__name__)


def run(conn: sqlite3.Connection, symbols: list[str], timeframes: tuple[str, ...], s: Settings) -> dict:
    """Scan RSI for `timeframes`; on 4h also refresh the watchlist and market breadth."""
    summary: dict = {}
    readings_by_tf: dict[str, list[rsi.RsiReading]] = {}
    for tf in timeframes:
        readings = rsi.scan(conn, symbols, tf, s)
        rsi.save_readings(conn, readings, keep=s.candle_history)
        readings_by_tf[tf] = readings
        b = rsi.breadth(readings, tf)
        summary[tf] = asdict(b)
        logger.info("RSI %s: %d coins, avg %.1f, %.0f%% above 50, zones %s",
                    tf, b.coins, b.avg_rsi, b.above_50 * 100, b.zone_counts)

    if "4h" in readings_by_tf:
        wl = watchlist.update(conn, readings_by_tf["4h"], s)
        summary["watchlist"] = [asdict(w) for w in wl]
        logger.info("Watchlist: %d coins (%d long, %d short)", len(wl),
                    sum(w.side_hint == "long" for w in wl), sum(w.side_hint == "short" for w in wl))
        b4 = summary["4h"]
        if b4["coins"]:
            at = max(r.open_time for r in readings_by_tf["4h"])
            with db.transaction(conn):
                conn.execute(
                    """
                    INSERT INTO market_snapshots(at, avg_rsi_4h, breadth_4h, data_json)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(at) DO UPDATE SET
                        avg_rsi_4h = excluded.avg_rsi_4h,
                        breadth_4h = excluded.breadth_4h,
                        data_json  = excluded.data_json
                    """,
                    (at, b4["avg_rsi"], b4["above_50"],
                     json.dumps({k: v for k, v in summary.items() if k != "watchlist"})),
                )
    return summary
