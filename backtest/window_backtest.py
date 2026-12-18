"""Backtest of fixed-window detection (last 84 x 4h candles = 2 weeks):
PIP rules and template matching, against the current pivot engine.

Same trade rules as backtest.final: retest entry (limit at the broken line, up
to 6 bars) and also breakout-close entry, textbook stop, measured-move target,
long-term + BTC 4h gate, yearly position. Older 60% vs newer 40%.

    python -m backtest.window_backtest
"""

from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from app import db
from app.indicators import atr as atr_fn
from app.patterns import window as W
from backtest.ablation import load, prior_ok, row
from backtest.events import H4, PATH, YEAR, coin_daily_trend, market_context
from backtest.experiment import simulate
from backtest.standard import summary, trend_filters

DEDUPE_BARS = 6
REVERSAL = {"double_top", "double_bottom", "head_shoulders", "inverse_head_shoulders",
            "rising_wedge", "falling_wedge"}


def collect(conn, n_win: int = W.WINDOW, threshold: float = 0.85, windows=None,
            methods=("pip", "template")) -> pd.DataFrame:
    """windows: several sizes scanned on every bar (dynamic window); the first
    size that fires a kind wins, and the kind is then muted for DEDUPE_BARS."""
    windows = windows or [n_win]
    syms = [r[0] for r in conn.execute("SELECT DISTINCT symbol FROM candles WHERE timeframe='4h'")]
    rows = []
    for si, s in enumerate(syms):
        df = db.load_candles(conn, s, "4h", limit=100_000)
        if len(df) < 300:
            continue
        high, low, close = (df[c].to_numpy(float) for c in ("high", "low", "close"))
        a = np.asarray(atr_fn(df), float)
        times = df.index.to_numpy()
        n = len(close)
        d50, d200 = coin_daily_trend(conn, s, times + H4)
        last_fire: dict[tuple, int] = {}
        prev_scores: dict = {w: {} for w in windows}
        for t in range(max(max(windows), 200), n - 1):
            if not np.isfinite(a[t]) or a[t] <= 0:
                continue
            found = []
            for nw in windows:
                sl = slice(t - nw + 1, t + 1)
                h, l, c = high[sl], low[sl], close[sl]
                if "pip" in methods:
                    found += [(nw, m) for m in W.detect_pip(h, l, c, a[t])]
                if "template" in methods:
                    scores = W.template_scores(c)
                    found += [(nw, m) for m in W.detect_template(h, l, c, a[t], scores, prev_scores[nw], threshold)]
                    prev_scores[nw] = scores
            for nw, m in found:
                n_win = nw
                key = (m.method, m.kind)
                if t - last_fire.get(key, -999) < DEDUPE_BARS:
                    continue
                last_fire[key] = t
                long = m.side == "long"
                if (m.stop - close[t]) * (1 if long else -1) >= 0:
                    continue  # stop on the wrong side of price
                j1 = min(n, t + 1 + PATH)
                y0 = max(0, t - YEAR)
                ylo, yhi = low[y0:t + 1].min(), high[y0:t + 1].max()
                lb = max(0, t - 2 * n_win)
                w0 = t - n_win + 1
                p0 = close[w0]
                rows.append(dict(
                    symbol=s, t=int(times[t]), kind=m.kind, side=m.side, method=m.method, window=nw,
                    label="reversal" if m.kind in REVERSAL else "continuation", score=m.score,
                    entry=close[t], stop=m.stop, target=m.target, trigger=m.trigger, atr=a[t],
                    bars_since_break=0, coin_d1=d50[t], coin_d1_200=d200[t],
                    prior_up=(p0 - low[lb:w0 + 1].min()) / a[t], prior_down=(high[lb:w0 + 1].max() - p0) / a[t],
                    height_atr=abs(m.target - m.trigger) / a[t],
                    yr_pos=(close[t] - ylo) / (yhi - ylo) if yhi > ylo else 0.5,
                    fut_line=m.trigger + m.slope * np.arange(1, j1 - t),
                    fut_high=high[t + 1:j1].copy(), fut_low=low[t + 1:j1].copy(),
                    fut_close=close[t + 1:j1].copy(),
                ))
        print(f"{si + 1}/{len(syms)} {s}: {len(rows)} events so far", file=sys.stderr, flush=True)
    return pd.DataFrame(rows)


def main() -> None:
    pd.set_option("display.width", 220)
    conn = db.connect("data/history.db")
    try:
        ev = pd.read_pickle("data/events_window.pkl")
    except FileNotFoundError:
        ev = collect(conn)
        ctx = market_context(conn)
        ev = ev.join(ctx, on="t").sort_values("t").reset_index(drop=True)
        ev.to_pickle("data/events_window.pkl")
    split = load("base").t.quantile(0.6)
    test = (ev.t >= split).to_numpy()
    long = (ev.side == "long").to_numpy()
    gate = trend_filters(ev)["longterm_all+btc4h"]
    year_ok = np.where(long, ev.yr_pos.to_numpy() > 1 / 3, ev.yr_pos.to_numpy() < 2 / 3)

    rows = []
    # Reference: current pivot engine with the final rules (no NWE).
    pe = load("pct_checks")
    rp = simulate(pe, "retest", "pattern", ("m", 1.0))
    pl = (pe.side == "long").to_numpy()
    pyr = np.where(pl, pe.yr_pos > 1 / 3, pe.yr_pos < 2 / 3)
    ptest = (pe.t >= split).to_numpy()
    pg = trend_filters(pe)["longterm_all+btc4h"]
    rows.append(row("ENGINE: no filter, retest", rp, np.ones(len(pe), bool), ptest))
    rows.append(row("ENGINE: gate, retest", rp, pg, ptest))
    rows.append(row("ENGINE: final rules, retest", rp, pg & prior_ok(pe, 0.5) & pyr, ptest))

    results = {}
    for entry in ("retest", "close"):
        r = simulate(ev, entry, "pattern", ("m", 1.0))
        results[entry] = r
        for meth in ("pip", "template"):
            mm = (ev.method == meth).to_numpy()
            rows.append(row(f"{meth.upper()}: no filter, {entry}", r, mm, test))
            rows.append(row(f"{meth.upper()}: gate, {entry}", r, mm & gate, test))
            rows.append(row(f"{meth.upper()}: gate + year pos, {entry}", r, mm & gate & year_ok, test))
            rows.append(row(f"{meth.upper()}: gate + year + prior 0.5x, {entry}", r,
                            mm & gate & year_ok & prior_ok(ev, 0.5), test))
    res = pd.DataFrame(rows)
    print("== Older 60% vs newer 40% ==")
    print(res.to_string(index=False))
    res.to_csv("backtest/reports/window_patterns.csv", index=False)

    r = results["retest"]
    for meth in ("pip", "template"):
        sel = (ev.method == meth).to_numpy() & gate & year_ok & ~np.isnan(r)
        tr = pd.DataFrame({"kind": ev.kind[sel], "side": ev.side[sel], "r": r[sel]})
        print(f"\n== {meth.upper()} per pattern, gate + year pos, retest, whole period ==")
        g = tr.groupby("kind").r
        print(pd.DataFrame({"trades": g.size(), "win%": g.apply(lambda x: round(100 * (x > 0).mean(), 1)),
                            "avg_R": g.mean().round(3)}).sort_values("avg_R", ascending=False).to_string())
        w = summary(tr.r.to_numpy())
        print(f"whole: {w}")

    # Overlap: how often the engine and the window methods fire on the same coin within 12 bars.
    pe_t = pe[pg].groupby("symbol").t.apply(np.array).to_dict()
    for meth in ("pip", "template"):
        sub = ev[(ev.method == meth) & gate]
        hit = [np.any(np.abs(pe_t.get(s, np.array([])) - t) <= 12 * H4) for s, t in zip(sub.symbol, sub.t)]
        print(f"{meth}: {np.mean(hit) * 100:.0f}% of gated signals also seen by the engine within 2 days")


if __name__ == "__main__":
    main()
