"""Collect every pattern breakout from history with its context and the next
price path, so exit / filter variants can be tested quickly.

    python -m backtest.events   ->  data/events.pkl
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from app import db
from app.indicators import rsi
from app.patterns import engine
from app.patterns.detectors import Params
from app.patterns.geometry import PivotTracker

PATH = 60  # future bars kept per event
H4 = 4 * 3600
D1 = 86400


def ema(x: pd.Series, n: int) -> pd.Series:
    return x.ewm(span=n, adjust=False, min_periods=n).mean()


def trend_series(close: pd.Series) -> pd.Series:
    e50, e200 = ema(close, 50), ema(close, 200)
    up = (close > e50) & (e50 > e200)
    down = (close < e50) & (e50 < e200)
    return pd.Series(np.where(up, 1, np.where(down, -1, 0)), index=close.index)


def market_context(conn) -> pd.DataFrame:
    """Per 4h timestamp: BTC 4h/1D trend, breadth (share of coins RSI>50), avg RSI."""
    syms = [r[0] for r in conn.execute("SELECT DISTINCT symbol FROM candles WHERE timeframe='4h'")]
    rsis = {}
    for s in syms:
        df = db.load_candles(conn, s, "4h", limit=100_000)
        if len(df) > 100:
            rsis[s] = rsi(df["close"])
    R = pd.DataFrame(rsis)
    ctx = pd.DataFrame(index=R.index)
    ctx["breadth"] = (R > 50).sum(axis=1) / R.notna().sum(axis=1)
    ctx["avg_rsi"] = R.mean(axis=1)
    ctx["avg_rsi_chg"] = ctx["avg_rsi"].diff()
    btc = db.load_candles(conn, "BTC_USDT", "4h", limit=100_000)["close"]
    ctx["btc_trend_4h"] = trend_series(btc).reindex(ctx.index)
    ctx["btc_ret_6"] = (btc / btc.shift(6) - 1).reindex(ctx.index)  # last 24h
    btc_d = db.load_candles(conn, "BTC_USDT", "1d", limit=100_000)["close"]
    td = trend_series(btc_d)
    # A daily candle is known once closed: shift its time to its close.
    td.index = td.index + D1
    ctx["btc_trend_1d"] = td.reindex(ctx.index + H4, method="ffill").to_numpy()
    return ctx


def coin_daily_trend(conn, symbol: str, times_close: np.ndarray) -> np.ndarray:
    d = db.load_candles(conn, symbol, "1d", limit=100_000)["close"]
    if len(d) < 60:
        return np.zeros(len(times_close))
    c = d.copy()
    e50 = ema(c, 50)
    tr = pd.Series(np.where(c > e50, 1, -1), index=c.index + D1)
    return tr.reindex(times_close, method="ffill").fillna(0).to_numpy()


def collect(conn) -> pd.DataFrame:
    prm = Params()
    syms = [r[0] for r in conn.execute("SELECT DISTINCT symbol FROM candles WHERE timeframe='4h'")]
    rows = []
    for s in syms:
        df = db.load_candles(conn, s, "4h", limit=100_000)
        if len(df) < 200:
            continue
        arr = engine.prepare(df)
        high, low, close, atr = arr["high"], arr["low"], arr["close"], arr["atr"]
        times = arr["times"]
        r = rsi(df["close"]).to_numpy()
        dtrend = coin_daily_trend(conn, s, times + H4)
        tracker = PivotTracker(high, low, atr, engine.PIVOT_LEFT, engine.PIVOT_RIGHT)
        pending, done, version = {}, set(), -1
        n = len(close)
        for t in range(30, n - 1):
            tracker.advance(t)
            if tracker.version != version:
                version = tracker.version
                for m in engine.detect(arrays=arr, as_of=t, prm=prm, pivots=tracker.pivots):
                    k = m.key()
                    if k not in done and k not in pending:
                        pending[k] = m.cand
            for k, cand in list(pending.items()):
                m = engine._track(cand, arr, t, prm)
                if m.status in ("failed", "expired"):
                    pending.pop(k); done.add(k); continue
                if m.status != "broken_out":
                    continue
                pending.pop(k); done.add(k)
                engine._score(m, arr)
                j1 = min(n, t + 1 + PATH)
                lo = max(0, t - 20)
                c = m.cand
                trig_line = c.trigger
                rows.append(dict(
                    symbol=s, t=int(times[t]), kind=m.kind, side=m.side, label=c.label,
                    score=m.score, entry=close[t], stop=m.stop, target=m.target,
                    trigger=m.trigger_level, atr=atr[t], bars_since_break=t - m.breakout_idx,
                    width=c.end_idx - c.start_idx,
                    vol_ratio=m.score_parts.get("breakout_volume_ratio") or 0.0,
                    rsi=r[t], rsi_min20=np.nanmin(r[lo:t + 1]), rsi_max20=np.nanmax(r[lo:t + 1]),
                    coin_d1=dtrend[t],
                    # future trigger-line values for retest entries
                    fut_line=np.array([trig_line.at(j) for j in range(t + 1, j1)]),
                    fut_high=high[t + 1:j1].copy(), fut_low=low[t + 1:j1].copy(),
                    fut_close=close[t + 1:j1].copy(),
                ))
    ev = pd.DataFrame(rows)
    return ev


if __name__ == "__main__":
    conn = db.connect("data/history.db")
    ctx = market_context(conn)
    ev = collect(conn)
    ev = ev.join(ctx, on="t")
    ev.to_pickle("data/events.pkl")
    print(len(ev), "events")
    print(ev[["breadth", "btc_trend_4h", "btc_trend_1d", "coin_d1"]].describe().T)
