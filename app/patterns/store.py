"""Save detected patterns and report the ones that just broke out."""

from __future__ import annotations

import logging
import sqlite3
import time

import pandas as pd

from app import db
from app.patterns import engine

logger = logging.getLogger(__name__)

FINAL = {"retested", "failed", "expired"}


def save(
    conn: sqlite3.Connection,
    symbol: str,
    timeframe: str,
    df: pd.DataFrame,
    matches: list[engine.PatternMatch],
    fresh_bars: int = engine.PIVOT_RIGHT + 1,
    now: float | None = None,
) -> list[dict]:
    """Upsert patterns. Returns rows that changed to broken_out in this call
    with a breakout in the last `fresh_bars` candles (new signal candidates)."""
    now = int(time.time() if now is None else now)
    times = df.index.to_numpy()
    last = len(df) - 1
    fresh: list[dict] = []
    with db.transaction(conn):
        for m in matches:
            c = m.cand
            start_t, end_t = int(times[c.start_idx]), int(times[c.end_idx])
            prev = conn.execute(
                "SELECT id, status FROM patterns WHERE symbol=? AND timeframe=? AND kind=? AND start_time=?",
                (symbol, timeframe, m.kind, start_t),
            ).fetchone()
            row = (m.status, end_t, m.trigger_level, m.target, engine.geometry_json(m, times),
                   m.score, now)
            if prev is None:
                cur = conn.execute(
                    """INSERT INTO patterns(symbol, timeframe, kind, side, status, start_time, end_time,
                       trigger_price, target_price, geometry_json, score, detected_at, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (symbol, timeframe, m.kind, m.side, m.status, start_t, *row[1:], now),
                )
                pid, old_status = cur.lastrowid, None
            else:
                pid, old_status = prev["id"], prev["status"]
                if old_status in FINAL or (old_status == "broken_out" and m.status != "broken_out"):
                    continue  # final states are not reopened; a breakout is never undone
                conn.execute(
                    """UPDATE patterns SET status=?, end_time=?, trigger_price=?, target_price=?,
                       geometry_json=?, score=?, updated_at=? WHERE id=?""",
                    (*row, pid),
                )
            if (m.status == "broken_out" and old_status != "broken_out"
                    and m.breakout_idx is not None and m.breakout_idx >= last - fresh_bars + 1):
                fresh.append({
                    "pattern_id": pid, "symbol": symbol, "timeframe": timeframe, "kind": m.kind,
                    "side": m.side, "score": m.score, "breakout_close": m.breakout_close,
                    "trigger": m.trigger_level, "stop": m.stop, "target": m.target,
                    "breakout_time": int(times[m.breakout_idx]),
                })
    return fresh


def scan(conn: sqlite3.Connection, symbols: list[str], timeframe: str = "4h", history: int = 300) -> list[dict]:
    """Run the engine on each symbol's stored candles; return fresh breakouts."""
    fresh: list[dict] = []
    found = 0
    for sym in symbols:
        df = db.load_candles(conn, sym, timeframe, limit=history)
        if len(df) < 60:
            continue
        try:
            ms = engine.detect(df)
        except Exception:
            logger.exception("pattern scan failed for %s", sym)
            continue
        found += len(ms)
        fresh += save(conn, sym, timeframe, df, ms)
    logger.info("Patterns %s: %d symbols scanned, %d patterns, %d fresh breakouts",
                timeframe, len(symbols), found, len(fresh))
    for f in fresh:
        logger.info("Breakout: %s %s %s score %.0f close %.6g target %.6g stop %.6g",
                    f["symbol"], f["kind"], f["side"], f["score"], f["breakout_close"], f["target"], f["stop"])
    return fresh
