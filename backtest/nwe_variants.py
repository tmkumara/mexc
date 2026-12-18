"""Nadaraya-Watson variants from the research, tested as filters on top of the
final rules (pct_checks events, long-term gate, prior trend, yearly position).

- Gaussian endpoint envelope (LuxAlgo endpoint mode, what we used first)
- Rational quadratic kernel (jdehorty, non-repainting): h=8, alpha=8,
  slope and crossover with a Gaussian kernel lagged by 2 (h=6)
- Same ideas on 4h instead of 1D

    python -m backtest.nwe_variants
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from app import db
from backtest.ablation import load, prior_ok, row
from backtest.experiment import simulate
from backtest.nwe_filter import attach
from backtest.standard import trend_filters

D1, H4 = 86400, 4 * 3600
WIN = 60


def kernel_endpoint(x: np.ndarray, weights: np.ndarray) -> np.ndarray:
    out = np.full(len(x), np.nan)
    if len(x) >= len(weights):
        out[len(weights) - 1:] = np.convolve(x, weights / weights.sum(), mode="valid")
    return out


def rq_weights(h=8.0, alpha=8.0, n=WIN):
    i = np.arange(n)
    return (1 + i ** 2 / (2 * alpha * h ** 2)) ** (-alpha)


def gauss_weights(h=6.0, n=WIN):
    i = np.arange(n)
    return np.exp(-0.5 * (i / h) ** 2)


def kernel_state(close: pd.Series, shift_sec: int) -> pd.DataFrame:
    x = close.to_numpy(dtype=float)
    rq = kernel_endpoint(x, rq_weights())
    g = kernel_endpoint(x, gauss_weights())
    out = pd.DataFrame({
        "rq_slope": np.sign(np.diff(rq, prepend=np.nan)),
        "rq_cross": np.sign(rq - g),          # +1: fast (rq) above lagged gaussian
        "rq_above": np.sign(x - rq),
    }, index=close.index + shift_sec)
    return out


def attach_kernels(ev: pd.DataFrame, conn) -> pd.DataFrame:
    parts = []
    for sym, g in ev.groupby("symbol"):
        cols = {}
        for tf, sec in (("1d", D1), ("4h", H4)):
            c = db.load_candles(conn, sym, tf, limit=100_000)["close"]
            k = kernel_state(c, sec) if len(c) > WIN + 5 else None
            when = g.t.to_numpy() + H4
            for col in ("rq_slope", "rq_cross", "rq_above"):
                cols[f"{tf}_{col}"] = (k[col].reindex(when, method="ffill").to_numpy()
                                       if k is not None else np.full(len(g), np.nan))
        parts.append(pd.DataFrame(cols, index=g.index))
    return ev.join(pd.concat(parts).sort_index())


def main() -> None:
    pd.set_option("display.width", 200)
    conn = db.connect("data/history.db")
    split = load("base").t.quantile(0.6)
    ev = attach_kernels(attach(load("pct_checks"), conn), conn)
    test = (ev.t >= split).to_numpy()
    r = simulate(ev, "retest", "pattern", ("m", 1.0))
    long = (ev.side == "long").to_numpy()
    sgn = np.where(long, 1, -1)
    has = ev.nw_slope.notna().to_numpy() & ev["1d_rq_slope"].notna().to_numpy()
    yp, pos = ev.yr_pos.to_numpy(), ev.nw_pos.to_numpy()
    final = (trend_filters(ev)["longterm_all+btc4h"] & prior_ok(ev, 0.5)
             & np.where(long, yp > 1 / 3, yp < 2 / 3) & has)
    room = np.where(long, pos < 0.8, pos > 0.2)
    g_slope = (ev.nw_slope.to_numpy() * sgn) > 0

    def agree(col):
        return (ev[col].to_numpy() * sgn) > 0

    rows = [
        row("FINAL rules", r, final, test),
        row("FINAL + Gaussian NWE slope + room (previous best)", r, final & g_slope & room, test),
        row("FINAL + RQ kernel slope (1D)", r, final & agree("1d_rq_slope"), test),
        row("FINAL + RQ kernel slope (1D) + room", r, final & agree("1d_rq_slope") & room, test),
        row("FINAL + RQ/Gaussian crossover (1D)", r, final & agree("1d_rq_cross"), test),
        row("FINAL + RQ crossover (1D) + room", r, final & agree("1d_rq_cross") & room, test),
        row("FINAL + price vs RQ line (1D)", r, final & agree("1d_rq_above"), test),
        row("FINAL + RQ slope (4h)", r, final & agree("4h_rq_slope"), test),
        row("FINAL + RQ crossover (4h)", r, final & agree("4h_rq_cross"), test),
        row("FINAL + Gaussian slope + room + RQ slope 4h", r, final & g_slope & room & agree("4h_rq_slope"), test),
        row("NW only: RQ slope 1D + room (no other gate)", r, has & agree("1d_rq_slope") & room, test),
    ]
    res = pd.DataFrame(rows)
    print(res.to_string(index=False))


if __name__ == "__main__":
    main()
