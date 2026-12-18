"""SQLite storage: schema, connection and the helpers used in phase 1.

One file database in WAL mode, shared by the worker and the web app.
Times are stored as UTC epoch seconds (INTEGER).
"""

from __future__ import annotations

import os
import sqlite3
import time
from collections.abc import Iterable, Sequence
from contextlib import contextmanager
from dataclasses import dataclass

import pandas as pd

SCHEMA_VERSION = 2

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- Coin universe: every MEXC USDT perpetual seen, with its latest 24h stats.
CREATE TABLE IF NOT EXISTS symbols (
    symbol          TEXT PRIMARY KEY,
    base            TEXT NOT NULL,
    quote           TEXT NOT NULL,
    turnover_24h    REAL NOT NULL DEFAULT 0,   -- USDT
    last_price      REAL,
    active          INTEGER NOT NULL DEFAULT 1, -- passes the volume filter
    updated_at      INTEGER NOT NULL
);

-- Closed candles only. open_time = candle start (UTC epoch seconds).
CREATE TABLE IF NOT EXISTS candles (
    symbol     TEXT NOT NULL,
    timeframe  TEXT NOT NULL,
    open_time  INTEGER NOT NULL,
    open       REAL NOT NULL,
    high       REAL NOT NULL,
    low        REAL NOT NULL,
    close      REAL NOT NULL,
    volume     REAL NOT NULL,
    PRIMARY KEY (symbol, timeframe, open_time)
) WITHOUT ROWID;

-- RSI heatmap: one row per symbol / timeframe / candle.
CREATE TABLE IF NOT EXISTS rsi_snapshots (
    symbol     TEXT NOT NULL,
    timeframe  TEXT NOT NULL,
    open_time  INTEGER NOT NULL,
    rsi        REAL NOT NULL,
    zone       TEXT NOT NULL,  -- overbought | strong | neutral | weak | oversold
    PRIMARY KEY (symbol, timeframe, open_time)
) WITHOUT ROWID;

-- Coins that hit an RSI extreme and are being watched for patterns.
CREATE TABLE IF NOT EXISTS watchlist (
    symbol        TEXT PRIMARY KEY,
    side_hint     TEXT NOT NULL,     -- long (from oversold) | short (from overbought)
    entered_at    INTEGER NOT NULL,
    last_extreme  INTEGER NOT NULL,  -- last candle still in the extreme zone
    expires_at    INTEGER NOT NULL
);

-- Detected patterns, from forming to broken out / retested / failed.
CREATE TABLE IF NOT EXISTS patterns (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol        TEXT NOT NULL,
    timeframe     TEXT NOT NULL,
    kind          TEXT NOT NULL,     -- double_top, inverse_head_shoulders, ...
    side          TEXT NOT NULL,     -- long | short
    status        TEXT NOT NULL,     -- forming | broken_out | retested | failed | expired
    start_time    INTEGER NOT NULL,
    end_time      INTEGER NOT NULL,
    trigger_price REAL,
    target_price  REAL,
    geometry_json TEXT NOT NULL,     -- pivots and lines, for drawing
    score         REAL,
    detected_at   INTEGER NOT NULL,
    updated_at    INTEGER NOT NULL,
    UNIQUE (symbol, timeframe, kind, start_time)
);

-- Confirmed signals sent to Telegram.
CREATE TABLE IF NOT EXISTS signals (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    pattern_id    INTEGER REFERENCES patterns(id),
    symbol        TEXT NOT NULL,
    side          TEXT NOT NULL,
    grade         TEXT NOT NULL,     -- A | B
    score         REAL NOT NULL,
    entry         REAL NOT NULL,
    stop          REAL NOT NULL,
    tp1           REAL NOT NULL,
    tp2           REAL,
    status        TEXT NOT NULL,     -- open | tp1 | tp2 | stopped | breakeven | failed | expired
    factors_json  TEXT NOT NULL,     -- every filter value and score part
    market_json   TEXT NOT NULL,     -- market gate snapshot
    created_at    INTEGER NOT NULL,
    closed_at     INTEGER,
    result_r      REAL,
    telegram_msg_id INTEGER
);

CREATE TABLE IF NOT EXISTS signal_events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    signal_id  INTEGER NOT NULL REFERENCES signals(id),
    event      TEXT NOT NULL,       -- tp1 | tp2 | stop | breakeven | invalidated | expired
    price      REAL,
    at         INTEGER NOT NULL
);

-- Market gate inputs, one row per 4h close.
CREATE TABLE IF NOT EXISTS market_snapshots (
    at            INTEGER PRIMARY KEY,
    btc_trend_4h  TEXT,
    btc_trend_1d  TEXT,
    avg_rsi_4h    REAL,
    breadth_4h    REAL,             -- share of coins with RSI > 50
    btc_dominance REAL,
    total_mcap    REAL,
    fear_greed    INTEGER,
    data_json     TEXT
);

CREATE TABLE IF NOT EXISTS news (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    source      TEXT NOT NULL,
    title       TEXT NOT NULL,
    url         TEXT NOT NULL UNIQUE,
    published_at INTEGER NOT NULL,
    coins       TEXT              -- comma-separated tags
);

CREATE INDEX IF NOT EXISTS idx_signals_status ON signals(status);
-- Alerts for the user: a pattern near its trigger, a breakout, a strong move.
CREATE TABLE IF NOT EXISTS alerts (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    kind          TEXT NOT NULL,     -- pattern_near | pattern_breakout | strong_move
    symbol        TEXT NOT NULL,
    timeframe     TEXT NOT NULL,
    dedupe_key    TEXT NOT NULL UNIQUE,
    payload_json  TEXT NOT NULL,
    created_at    INTEGER NOT NULL,
    sent_at       INTEGER
);

CREATE INDEX IF NOT EXISTS idx_patterns_status ON patterns(status);
CREATE INDEX IF NOT EXISTS idx_alerts_created ON alerts(created_at);
CREATE INDEX IF NOT EXISTS idx_news_published ON news(published_at);
"""


def connect(db_path: str) -> sqlite3.Connection:
    if db_path != ":memory:":
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.execute(
        "INSERT OR REPLACE INTO meta(key, value) VALUES ('schema_version', ?)",
        (str(SCHEMA_VERSION),),
    )
    conn.commit()


@contextmanager
def transaction(conn: sqlite3.Connection):
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


# ── symbols ────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class SymbolInfo:
    symbol: str
    base: str
    quote: str
    turnover_24h: float
    last_price: float | None
    active: bool


def upsert_symbols(conn: sqlite3.Connection, rows: Iterable[SymbolInfo]) -> None:
    now = int(time.time())
    with transaction(conn):
        conn.executemany(
            """
            INSERT INTO symbols(symbol, base, quote, turnover_24h, last_price, active, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(symbol) DO UPDATE SET
                turnover_24h = excluded.turnover_24h,
                last_price   = excluded.last_price,
                active       = excluded.active,
                updated_at   = excluded.updated_at
            """,
            [
                (r.symbol, r.base, r.quote, r.turnover_24h, r.last_price, int(r.active), now)
                for r in rows
            ],
        )


def mark_missing_inactive(conn: sqlite3.Connection, present: Sequence[str]) -> None:
    """Delisted symbols (not in the latest contract list) stop being scanned."""
    with transaction(conn):
        if not present:
            conn.execute("UPDATE symbols SET active = 0")
            return
        marks = ",".join("?" * len(present))
        conn.execute(f"UPDATE symbols SET active = 0 WHERE symbol NOT IN ({marks})", list(present))


def active_symbols(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        "SELECT symbol FROM symbols WHERE active = 1 ORDER BY turnover_24h DESC"
    ).fetchall()
    return [r["symbol"] for r in rows]


# ── candles ────────────────────────────────────────────────────────────────

CANDLE_COLUMNS = ["open", "high", "low", "close", "volume"]


def save_candles(conn: sqlite3.Connection, symbol: str, timeframe: str, df: pd.DataFrame) -> int:
    """Upsert closed candles. df is indexed by open_time (epoch seconds)."""
    if df.empty:
        return 0
    rows = [
        (symbol, timeframe, int(ts), float(r.open), float(r.high), float(r.low), float(r.close), float(r.volume))
        for ts, r in df[CANDLE_COLUMNS].iterrows()
    ]
    with transaction(conn):
        conn.executemany(
            """
            INSERT INTO candles(symbol, timeframe, open_time, open, high, low, close, volume)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(symbol, timeframe, open_time) DO UPDATE SET
                open = excluded.open, high = excluded.high, low = excluded.low,
                close = excluded.close, volume = excluded.volume
            """,
            rows,
        )
    return len(rows)


def load_candles(
    conn: sqlite3.Connection, symbol: str, timeframe: str, limit: int = 300
) -> pd.DataFrame:
    """Latest `limit` candles, oldest first, indexed by open_time (epoch seconds)."""
    rows = conn.execute(
        """
        SELECT open_time, open, high, low, close, volume FROM candles
        WHERE symbol = ? AND timeframe = ?
        ORDER BY open_time DESC LIMIT ?
        """,
        (symbol, timeframe, limit),
    ).fetchall()
    df = pd.DataFrame([dict(r) for r in rows], columns=["open_time", *CANDLE_COLUMNS])
    df = df.set_index("open_time").sort_index()
    return df


def last_candle_time(conn: sqlite3.Connection, symbol: str, timeframe: str) -> int | None:
    row = conn.execute(
        "SELECT MAX(open_time) AS t FROM candles WHERE symbol = ? AND timeframe = ?",
        (symbol, timeframe),
    ).fetchone()
    return row["t"] if row and row["t"] is not None else None


def prune_candles(conn: sqlite3.Connection, timeframe: str, keep: int) -> None:
    """Keep only the newest `keep` candles per symbol for a timeframe."""
    with transaction(conn):
        conn.execute(
            """
            DELETE FROM candles
            WHERE timeframe = ? AND (symbol, open_time) IN (
                SELECT symbol, open_time FROM (
                    SELECT symbol, open_time,
                           ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY open_time DESC) AS rn
                    FROM candles WHERE timeframe = ?
                ) WHERE rn > ?
            )
            """,
            (timeframe, timeframe, keep),
        )


# ── alerts ─────────────────────────────────────────────────────────────────

def add_alert(conn: sqlite3.Connection, kind: str, symbol: str, timeframe: str, key: str,
              payload: dict, now: float | None = None) -> int | None:
    """Store an alert once per key. Returns its id, or None if it already exists."""
    import json

    with transaction(conn):
        cur = conn.execute(
            """INSERT OR IGNORE INTO alerts(kind, symbol, timeframe, dedupe_key, payload_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (kind, symbol, timeframe, key, json.dumps(payload), int(time.time() if now is None else now)),
        )
    return cur.lastrowid if cur.rowcount else None


def unsent_alerts(conn: sqlite3.Connection, since: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM alerts WHERE sent_at IS NULL AND created_at >= ? ORDER BY id", (since,)
    ).fetchall()


def mark_alert_sent(conn: sqlite3.Connection, alert_id: int, now: float | None = None) -> None:
    with transaction(conn):
        conn.execute("UPDATE alerts SET sent_at=? WHERE id=?", (int(time.time() if now is None else now), alert_id))
