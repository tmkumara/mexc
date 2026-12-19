"""Does a daily Nadaraya-Watson Envelope filter improve the 4h pattern trades?

NWE: causal (endpoint) Gaussian kernel, bandwidth 8, envelope = 3 x mean
absolute error, adapted from Nadaraya-Watson Envelope [LuxAlgo] (CC BY-NC-SA
4.0), as in the old bot's nwe_rsi_local.py. Daily history is only ~2 years,
so the kernel uses 60 bars (weights past 40 lags are below 1e-5) and the
error average 100 bars instead of 499.

    python -m backtest.nwe_filter
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from app import db
from app.indicators import rsi
from backtest.ablation import load, prior_ok, row
from backtest.experiment import simulate
from backtest.standard import trend_filters

D1, H4 = 86400, 4 * 3600
KERNEL, ERR, BW, MULT = 60, 100, 8.0, 3.0
SIGNAL_DAYS = 10


def nwe_daily(close: pd.Series) -> pd.DataFrame:
    lags = np.arange(KERNEL)
    w = np.exp(-0.5 * (lags / BW) ** 2)
    w /= w.sum()
    out = pd.DataFrame(index=close.index)
    out["close"] = close
    out["center"] = np.nan
    if len(close) >= KERNEL:
        out.iloc[KERNEL - 1:, out.columns.get_loc("center")] = np.convolve(close.to_numpy(), w, mode="valid")
    width = (close - out.center).abs().rolling(ERR, min_periods=30).mean() * MULT
    out["upper"], out["lower"] = out.center + width, out.center - width
    out["slope"] = np.sign(out.center.diff())
    out["pos"] = (close - out.lower) / (out.upper - out.lower)
    # Old-bot style signal: close outside a band, then back inside (RSI extreme on the way).
    r = rsi(close).to_numpy()
    sig = np.zeros(len(close))
    state, ext = 0, None
    for i, (c, lo, up) in enumerate(zip(close.to_numpy(), out.lower.to_numpy(), out.upper.to_numpy())):
        if not np.isfinite(lo) or not np.isfinite(r[i]):
            continue
        if c < lo:
            state, ext = 1, min(ext, r[i]) if state == 1 else r[i]
        elif c > up:
            state, ext = -1, max(ext, r[i]) if state == -1 else r[i]
        else:
            if state == 1 and ext <= 30:
                sig[i] = 1
            elif state == -1 and ext >= 70:
                sig[i] = -1
            state, ext = 0, None
    out["signal"] = sig
    # Last signal within SIGNAL_DAYS: +1 / -1 / 0
    last = pd.Series(np.where(sig != 0, sig, np.nan), index=close.index).ffill(limit=SIGNAL_DAYS - 1)
    out["recent_signal"] = last.fillna(0)
    out.index = out.index + D1  # known when the daily candle closes
    return out


def attach(ev: pd.DataFrame, conn) -> pd.DataFrame:
    cols = ["slope", "pos", "recent_signal", "center", "close"]
    parts = []
    for sym, g in ev.groupby("symbol"):
        d = db.load_candles(conn, sym, "1d", limit=100_000)["close"]
        if len(d) < KERNEL + 30:
            parts.append(pd.DataFrame({c: np.nan for c in cols}, index=g.index))
            continue
        n = nwe_daily(d)[cols]
        m = n.reindex(g.t.to_numpy() + H4, method="ffill")
        m.index = g.index
        parts.append(m)
    a = pd.concat(parts).sort_index()
    a.columns = ["nw_" + c for c in cols]
    return ev.join(a)


def main() -> None:
    pd.set_option("display.width", 200)
    conn = db.connect("data/history.db")
    split = load("base").t.quantile(0.6)
    rows = []
    for name in ("base", "pct_checks"):
        ev = attach(load(name), conn)
        test = (ev.t >= split).to_numpy()
        r = simulate(ev, "retest", "pattern", ("m", 1.0))
        long = (ev.side == "long").to_numpy()
        has = ev.nw_slope.notna().to_numpy()
        slope = np.where(long, ev.nw_slope > 0, ev.nw_slope < 0) & has
        above = np.where(long, ev.nw_close > ev.nw_center, ev.nw_close < ev.nw_center) & has
        pos = ev.nw_pos.to_numpy()
        stretch = np.where(long, pos < 0.35, pos > 0.65) & has            # near the band edge the trade fades
        room = np.where(long, pos < 0.8, pos > 0.2) & has                 # not already at the far band
        sig = np.where(long, ev.nw_recent_signal > 0, ev.nw_recent_signal < 0) & has
        if name == "base":
            rows.append(row("base: no filter at all", r, has, test))
            rows.append(row("base: NW slope only", r, slope, test))
            rows.append(row("base: NW price vs centre only", r, above, test))
            rows.append(row("base: NW slope + price vs centre", r, slope & above, test))
            rows.append(row("base: NW stretched to the band (fade)", r, stretch, test))
            rows.append(row("base: NW room to the far band", r, room, test))
            rows.append(row("base: NW slope + room", r, slope & room, test))
            rows.append(row("base: NWE signal in last 10 days", r, sig, test))
            gate = trend_filters(ev)["longterm_all+btc4h"] & has
            rows.append(row("base: current long-term gate (same coins)", r, gate, test))
        else:
            gate = trend_filters(ev)["longterm_all+btc4h"]
            yp = ev.yr_pos.to_numpy()
            kept = gate & prior_ok(ev, 0.5) & np.where(long, yp > 1 / 3, yp < 2 / 3) & has
            rows.append(row("FINAL rules (same coins)", r, kept, test))
            rows.append(row("FINAL + NW slope", r, kept & slope, test))
            rows.append(row("FINAL + NW room", r, kept & room, test))
            rows.append(row("FINAL + NW slope + room", r, kept & slope & room, test))
            p = prior_ok(ev, 0.5) & np.where(long, yp > 1 / 3, yp < 2 / 3)
            rows.append(row("NW slope + room instead of long-term gate (+ kept rules)", r, p & slope & room, test))
            rows.append(row("NW slope + room + BTC 4h (+ kept rules)", r,
                            p & slope & room & trend_filters(ev)["btc4h"], test))
    res = pd.DataFrame(rows)
    print(res.to_string(index=False))


if __name__ == "__main__":
    main()
