"""Market regime from stored candles: bull, bear or mixed.

bull: BTC above its daily EMA200, BTC weekly trend up, BTC 4h trend up and
      more than 60% of coins above their daily EMA50. bear: the mirror (< 40%).
The 4-year backtest found shorts in a bear regime to be the only setup that
held up; longs lost in every regime.
"""

from __future__ import annotations

import sqlite3

import numpy as np
import pandas as pd

from app import db

D1 = 86400


def _ema(x: pd.Series, n: int) -> pd.Series:
    return x.ewm(span=n, adjust=False, min_periods=n).mean()


def _trend(close: pd.Series) -> int:
    e50, e200 = _ema(close, 50), _ema(close, 200)
    if len(close) < 200 or np.isnan(e200.iloc[-1]):
        return 0
    c = close.iloc[-1]
    if c > e50.iloc[-1] > e200.iloc[-1]:
        return 1
    if c < e50.iloc[-1] < e200.iloc[-1]:
        return -1
    return 0


def compute(conn: sqlite3.Connection, symbols: list[str], btc: str = "BTC_USDT") -> dict:
    d = db.load_candles(conn, btc, "1d", limit=400)["close"]
    h4 = db.load_candles(conn, btc, "4h", limit=400)["close"]
    out = {"btc_d1_200": 0, "btc_weekly": 0, "btc_4h": _trend(h4), "breadth_d1": None}
    if len(d) >= 200:
        out["btc_d1_200"] = 1 if d.iloc[-1] > _ema(d, 200).iloc[-1] else -1
    if len(d) >= 30:
        wk = d.copy()
        wk.index = pd.to_datetime(wk.index + D1, unit="s")
        wk = wk.resample("W-MON", label="right", closed="left").last().dropna()
        e21 = _ema(wk, 21)
        if len(wk) > 22 and not np.isnan(e21.iloc[-1]):
            slope = e21.iloc[-1] - e21.iloc[-2]
            if wk.iloc[-1] > e21.iloc[-1] and slope > 0:
                out["btc_weekly"] = 1
            elif wk.iloc[-1] < e21.iloc[-1] and slope < 0:
                out["btc_weekly"] = -1
    above = []
    for s in symbols:
        c = db.load_candles(conn, s, "1d", limit=120)["close"]
        if len(c) >= 60:
            above.append(float(c.iloc[-1] > _ema(c, 50).iloc[-1]))
    if above:
        out["breadth_d1"] = round(float(np.mean(above)), 3)
    b = out["breadth_d1"] if out["breadth_d1"] is not None else 0.5
    parts = (out["btc_d1_200"], out["btc_weekly"], out["btc_4h"])
    if all(p > 0 for p in parts) and b > 0.6:
        out["regime"] = "bull"
    elif all(p < 0 for p in parts) and b < 0.4:
        out["regime"] = "bear"
    else:
        out["regime"] = "mixed"
    return out


def side_fits(regime: str, side: str) -> bool:
    return (regime == "bear" and side == "short") or (regime == "bull" and side == "long")
