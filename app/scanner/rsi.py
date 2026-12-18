"""Own RSI heatmap: RSI(14) for every coin, CoinGlass-style zones, market breadth.

Computed from our stored closed candles, so no CoinGlass API is needed.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from dataclasses import dataclass

import numpy as np
import pandas as pd

from app import db
from app.config import Settings

ZONES = ("overbought", "strong", "neutral", "weak", "oversold")

# Wilder's RSI needs some warm-up before it matches TradingView / CoinGlass.
MIN_CANDLES = 100


def _rma(x: np.ndarray, period: int) -> np.ndarray:
    """Wilder's moving average, seeded with the simple mean of the first `period` values
    (same as TradingView `ta.rma`)."""
    out = np.full(len(x), np.nan)
    if len(x) < period:
        return out
    out[period - 1] = x[:period].mean()
    for i in range(period, len(x)):
        out[i] = (out[i - 1] * (period - 1) + x[i]) / period
    return out


def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    """Wilder's RSI, matching TradingView `ta.rsi` (and so CoinGlass)."""
    delta = close.diff().to_numpy()[1:]
    gain = np.clip(delta, 0, None)
    loss = np.clip(-delta, 0, None)
    avg_gain = _rma(gain, period)
    avg_loss = _rma(loss, period)
    with np.errstate(divide="ignore", invalid="ignore"):
        values = 100.0 - 100.0 / (1.0 + avg_gain / avg_loss)
    values = np.where(avg_loss == 0, 100.0, values)                       # only gains
    values = np.where((avg_gain == 0) & (avg_loss == 0), 50.0, values)    # flat
    values = np.where(np.isnan(avg_gain), np.nan, values)
    return pd.Series(np.concatenate([[np.nan], values]), index=close.index, name="rsi")


def zone_of(value: float, s: Settings) -> str:
    if value > s.rsi_overbought:
        return "overbought"
    if value >= s.rsi_strong:
        return "strong"
    if value > s.rsi_weak:
        return "neutral"
    if value >= s.rsi_oversold:
        return "weak"
    return "oversold"


@dataclass(frozen=True)
class RsiReading:
    symbol: str
    timeframe: str
    open_time: int      # open time of the last closed candle
    rsi: float
    prev_rsi: float     # one candle earlier, for "rising / falling"
    zone: str
    close: float


@dataclass(frozen=True)
class Breadth:
    timeframe: str
    coins: int
    avg_rsi: float
    above_50: float           # share of coins with RSI > 50, 0..1
    avg_rsi_change: float     # average RSI now minus one candle ago
    zone_counts: dict[str, int]


def scan(conn: sqlite3.Connection, symbols: list[str], timeframe: str, s: Settings) -> list[RsiReading]:
    """Latest RSI reading per symbol. Symbols with too little history are skipped."""
    out: list[RsiReading] = []
    for sym in symbols:
        df = db.load_candles(conn, sym, timeframe, limit=max(s.candle_history, MIN_CANDLES))
        if len(df) < MIN_CANDLES:
            continue
        series = rsi(df["close"], s.rsi_period).dropna()
        if len(series) < 2:
            continue
        now, prev = float(series.iloc[-1]), float(series.iloc[-2])
        out.append(
            RsiReading(
                symbol=sym,
                timeframe=timeframe,
                open_time=int(series.index[-1]),
                rsi=round(now, 2),
                prev_rsi=round(prev, 2),
                zone=zone_of(now, s),
                close=float(df["close"].iloc[-1]),
            )
        )
    return out


def breadth(readings: list[RsiReading], timeframe: str) -> Breadth:
    rows = [r for r in readings if r.timeframe == timeframe]
    if not rows:
        return Breadth(timeframe, 0, float("nan"), float("nan"), float("nan"), {z: 0 for z in ZONES})
    counts = Counter(r.zone for r in rows)
    return Breadth(
        timeframe=timeframe,
        coins=len(rows),
        avg_rsi=round(sum(r.rsi for r in rows) / len(rows), 2),
        above_50=round(sum(r.rsi > 50 for r in rows) / len(rows), 4),
        avg_rsi_change=round(sum(r.rsi - r.prev_rsi for r in rows) / len(rows), 2),
        zone_counts={z: counts.get(z, 0) for z in ZONES},
    )


def save_readings(conn: sqlite3.Connection, readings: list[RsiReading], keep: int = 300) -> None:
    with db.transaction(conn):
        conn.executemany(
            """
            INSERT INTO rsi_snapshots(symbol, timeframe, open_time, rsi, zone)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(symbol, timeframe, open_time) DO UPDATE SET
                rsi = excluded.rsi, zone = excluded.zone
            """,
            [(r.symbol, r.timeframe, r.open_time, r.rsi, r.zone) for r in readings],
        )
    for tf in {r.timeframe for r in readings}:
        with db.transaction(conn):
            conn.execute(
                """
                DELETE FROM rsi_snapshots
                WHERE timeframe = ? AND (symbol, open_time) IN (
                    SELECT symbol, open_time FROM (
                        SELECT symbol, open_time,
                               ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY open_time DESC) AS rn
                        FROM rsi_snapshots WHERE timeframe = ?
                    ) WHERE rn > ?
                )
                """,
                (tf, tf, keep),
            )


def latest_heatmap(conn: sqlite3.Connection, timeframe: str) -> list[dict]:
    """Newest reading per symbol, for the dashboard and /rsi command."""
    rows = conn.execute(
        """
        SELECT r.symbol, r.rsi, r.zone, r.open_time FROM rsi_snapshots r
        JOIN (SELECT symbol, MAX(open_time) AS t FROM rsi_snapshots
              WHERE timeframe = ? GROUP BY symbol) m
          ON r.symbol = m.symbol AND r.open_time = m.t
        JOIN symbols s ON s.symbol = r.symbol AND s.active = 1
        WHERE r.timeframe = ?
        ORDER BY r.rsi DESC
        """,
        (timeframe, timeframe),
    ).fetchall()
    return [dict(r) for r in rows]
