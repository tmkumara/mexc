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

    # Long-term: BTC vs daily EMA200, BTC weekly direction, daily market breadth.
    when = ctx.index + H4  # moment the 4h candle closes
    e200 = ema(btc_d, 200)
    above200 = pd.Series(np.where(e200.isna(), 0, np.where(btc_d > e200, 1, -1)), index=btc_d.index + D1)
    ctx["btc_d1_200"] = above200.reindex(when, method="ffill").fillna(0).to_numpy()
    wk = btc_d.copy()
    wk.index = pd.to_datetime(wk.index + D1, unit="s")
    wk = wk.resample("W-MON", label="right", closed="left").last().dropna()
    e21 = ema(wk, 21)
    wtrend = np.where(e21.isna(), 0, np.where((wk > e21) & (e21.diff() > 0), 1,
                                              np.where((wk < e21) & (e21.diff() < 0), -1, 0)))
    wtrend = pd.Series(wtrend, index=wk.index.as_unit("s").asi8)
    ctx["btc_weekly"] = wtrend.reindex(when, method="ffill").fillna(0).to_numpy()
    above = {}
    for s in syms:
        d = db.load_candles(conn, s, "1d", limit=100_000)["close"]
        if len(d) >= 60:
            e50 = ema(d, 50)
            above[s] = pd.Series(np.where(e50.isna(), np.nan, (d > e50).astype(float)), index=d.index + D1)
    A = pd.DataFrame(above).sort_index()
    breadth_d = A.mean(axis=1)
    ctx["breadth_d1"] = breadth_d.reindex(when, method="ffill").to_numpy()
    return ctx


def coin_daily_trend(conn, symbol: str, times_close: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Coin close vs daily EMA50 and vs daily EMA200 (+1 above, -1 below, 0 unknown)."""
    d = db.load_candles(conn, symbol, "1d", limit=100_000)["close"]
    if len(d) < 60:
        z = np.zeros(len(times_close))
        return z, z
    out = []
    for n in (50, 200):
        e = ema(d, n)
        tr = pd.Series(np.where(e.isna(), 0, np.where(d > e, 1, -1)), index=d.index + D1)
        out.append(tr.reindex(times_close, method="ffill").fillna(0).to_numpy())
    return out[0], out[1]


VARIANTS = {
    "base": Params(),
    "adj_targets": Params(adjusted_targets=True),
    "strict_touches": Params(strict_touches=True),
    "armpit": Params(armpit_trigger=True),
    "pct_checks": Params(pct_checks=True),
    "multiscale": Params(pivot_scales=(3, 5, 8)),
}
YEAR = 6 * 365  # 4h bars in a year


TF_SEC = {"4h": H4, "1d": D1}
YEAR_BARS = {"4h": YEAR, "1d": 365}


def collect(conn, prm: Params | None = None, tf: str = "4h") -> pd.DataFrame:
    """Every breakout on timeframe `tf` with its context and future path.
    Market context columns are joined by the caller (see __main__ / daily)."""
    prm = prm or Params()
    step = TF_SEC[tf]
    syms = [r[0] for r in conn.execute("SELECT DISTINCT symbol FROM candles WHERE timeframe=?", (tf,))]
    rows = []
    for s in syms:
        df = db.load_candles(conn, s, tf, limit=100_000)
        if len(df) < (200 if tf == "4h" else 120):
            continue
        arr = engine.prepare(df)
        high, low, close, atr = arr["high"], arr["low"], arr["close"], arr["atr"]
        times = arr["times"]
        r = rsi(df["close"]).to_numpy()
        dtrend, dtrend200 = coin_daily_trend(conn, s, times + step)  # known at candle close
        trackers = [PivotTracker(high, low, atr, w, w) for w in prm.pivot_scales]
        pending, done, version = {}, set(), -1
        n = len(close)
        for t in range(30, n - 1):
            for tr in trackers:
                tr.advance(t)
            v = sum(tr.version for tr in trackers)
            if v != version:
                version = v
                for m in engine.detect(arrays=arr, as_of=t, prm=prm, pivots=[tr.pivots for tr in trackers]):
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
                s0, w = c.start_idx, max(c.end_idx - c.start_idx, 10)
                lb = max(0, s0 - w)
                p0 = c.pivots[0].price
                prior_up = (p0 - low[lb:s0 + 1].min()) / atr[t] if s0 > lb else 0.0
                prior_down = (high[lb:s0 + 1].max() - p0) / atr[t] if s0 > lb else 0.0
                hs = [p.price for p in c.pivots if p.kind == "H"]
                ls_ = [p.price for p in c.pivots if p.kind == "L"]
                bust = max(hs) if m.side == "short" else min(ls_)
                height = (max(hs) - min(ls_)) if hs and ls_ else c.measure
                y0 = max(0, t - YEAR_BARS[tf])
                ylo, yhi = low[y0:t + 1].min(), high[y0:t + 1].max()
                rows.append(dict(
                    symbol=s, t=int(times[t]), kind=m.kind, side=m.side, label=c.label,
                    score=m.score, entry=close[t], stop=m.stop, target=m.target,
                    trigger=m.trigger_level, atr=atr[t], bars_since_break=t - m.breakout_idx,
                    width=c.end_idx - c.start_idx,
                    vol_ratio=m.score_parts.get("breakout_volume_ratio") or 0.0,
                    rsi=r[t], rsi_min20=np.nanmin(r[lo:t + 1]), rsi_max20=np.nanmax(r[lo:t + 1]),
                    coin_d1=dtrend[t], coin_d1_200=dtrend200[t],
                    prior_up=prior_up, prior_down=prior_down, height_atr=height / atr[t],
                    bust_level=bust, yr_pos=(close[t] - ylo) / (yhi - ylo) if yhi > ylo else 0.5,
                    # future trigger-line values for retest entries
                    fut_line=np.array([trig_line.at(j) for j in range(t + 1, j1)]),
                    fut_high=high[t + 1:j1].copy(), fut_low=low[t + 1:j1].copy(),
                    fut_close=close[t + 1:j1].copy(),
                ))
    ev = pd.DataFrame(rows)
    return ev


if __name__ == "__main__":
    import sys

    names = sys.argv[1:] or ["base"]
    conn = db.connect("data/history.db")
    ctx = market_context(conn)
    for name in names:
        ev = collect(conn, VARIANTS[name]).join(ctx, on="t")
        ev.to_pickle(f"data/events_{name}.pkl")
        if name == "base":
            ev.to_pickle("data/events.pkl")
        print(name, len(ev), "events")
    print(ev[["breadth", "btc_trend_4h", "btc_trend_1d", "coin_d1", "coin_d1_200", "btc_d1_200", "btc_weekly", "breadth_d1"]].describe().T.round(2))
