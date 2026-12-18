"""Watchlist: coins that hit 4h overbought / oversold, kept for pattern scanning.

- Oversold reading  -> side hint "long"  (look for bullish reversals)
- Overbought reading -> side hint "short" (look for bearish reversals)
- A coin stays for `watchlist_expiry_candles` 4h candles after its last extreme.
- A coin that flips from one extreme to the other restarts with the new side.
"""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass

from app import db
from app.config import TIMEFRAME_SECONDS, Settings
from app.scanner.rsi import RsiReading

H4 = TIMEFRAME_SECONDS["4h"]


@dataclass(frozen=True)
class WatchItem:
    symbol: str
    side_hint: str
    entered_at: int
    last_extreme: int
    expires_at: int


def side_for_zone(zone: str) -> str | None:
    return {"oversold": "long", "overbought": "short"}.get(zone)


def update(
    conn: sqlite3.Connection,
    readings_4h: list[RsiReading],
    s: Settings,
    now: float | None = None,
) -> list[WatchItem]:
    """Apply the latest 4h readings, drop expired entries, return the watchlist."""
    now = int(time.time() if now is None else now)
    with db.transaction(conn):
        for r in readings_4h:
            if r.timeframe != "4h":
                continue
            side = side_for_zone(r.zone)
            if side is None:
                continue
            # Expiry counts from the close of the extreme candle.
            expires = r.open_time + H4 + s.watchlist_expiry_candles * H4
            conn.execute(
                """
                INSERT INTO watchlist(symbol, side_hint, entered_at, last_extreme, expires_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(symbol) DO UPDATE SET
                    entered_at   = CASE WHEN watchlist.side_hint = excluded.side_hint
                                        THEN watchlist.entered_at ELSE excluded.entered_at END,
                    side_hint    = excluded.side_hint,
                    last_extreme = MAX(CASE WHEN watchlist.side_hint = excluded.side_hint
                                            THEN watchlist.last_extreme ELSE 0 END,
                                       excluded.last_extreme),
                    expires_at   = MAX(CASE WHEN watchlist.side_hint = excluded.side_hint
                                            THEN watchlist.expires_at ELSE 0 END,
                                       excluded.expires_at)
                """,
                (r.symbol, side, r.open_time, r.open_time, expires),
            )
        conn.execute("DELETE FROM watchlist WHERE expires_at <= ?", (now,))
    return current(conn)


def current(conn: sqlite3.Connection) -> list[WatchItem]:
    rows = conn.execute(
        "SELECT symbol, side_hint, entered_at, last_extreme, expires_at FROM watchlist "
        "ORDER BY last_extreme DESC, symbol"
    ).fetchall()
    return [WatchItem(**dict(r)) for r in rows]


def scan_targets(conn: sqlite3.Connection, s: Settings) -> list[str]:
    """Symbols the pattern engine should scan: watchlist plus core symbols."""
    syms = [w.symbol for w in current(conn)]
    for core in s.core_symbols:
        if core not in syms:
            syms.append(core)
    return syms
