"""Shared indicator math (Wilder smoothing, RSI, ATR), TradingView-compatible."""

from __future__ import annotations

import numpy as np
import pandas as pd


def rma(x: np.ndarray, period: int) -> np.ndarray:
    """Wilder's moving average seeded with the simple mean of the first `period`
    non-NaN values (TradingView `ta.rma`)."""
    x = np.asarray(x, dtype=float)
    out = np.full(len(x), np.nan)
    valid = np.flatnonzero(~np.isnan(x))
    if len(valid) < period:
        return out
    first = valid[0]
    seed_end = first + period
    out[seed_end - 1] = x[first:seed_end].mean()
    for i in range(seed_end, len(x)):
        out[i] = (out[i - 1] * (period - 1) + x[i]) / period
    return out


def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    """Wilder's RSI, matching TradingView `ta.rsi` (and so CoinGlass)."""
    delta = close.diff().to_numpy()[1:]
    gain = np.clip(delta, 0, None)
    loss = np.clip(-delta, 0, None)
    avg_gain = rma(gain, period)
    avg_loss = rma(loss, period)
    with np.errstate(divide="ignore", invalid="ignore"):
        values = 100.0 - 100.0 / (1.0 + avg_gain / avg_loss)
    values = np.where(avg_loss == 0, 100.0, values)                       # only gains
    values = np.where((avg_gain == 0) & (avg_loss == 0), 50.0, values)    # flat
    values = np.where(np.isnan(avg_gain), np.nan, values)
    return pd.Series(np.concatenate([[np.nan], values]), index=close.index, name="rsi")


def atr(df: pd.DataFrame, period: int = 14) -> np.ndarray:
    """Wilder's Average True Range."""
    high = df["high"].to_numpy(dtype=float)
    low = df["low"].to_numpy(dtype=float)
    close = df["close"].to_numpy(dtype=float)
    prev_close = np.concatenate([[np.nan], close[:-1]])
    tr = np.nanmax(np.vstack([high - low, np.abs(high - prev_close), np.abs(low - prev_close)]), axis=0)
    return rma(tr, period)
