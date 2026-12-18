"""Textbook stop and target per pattern, with long-term trend filters.

Entry: breakout close, or a limit at the broken line (retest, up to 6 bars).
Stop: the pattern's textbook stop. Target: the pattern's measured move.
Settings are compared on the older 60% and checked on the newer 40%.

    python -m backtest.standard   (after python -m backtest.events)
"""

from __future__ import annotations

import itertools

import numpy as np
import pandas as pd

from backtest.experiment import simulate


def trend_filters(ev: pd.DataFrame) -> dict[str, np.ndarray]:
    long = (ev.side == "long").to_numpy()

    def side(col, strict=False):
        v = ev[col].to_numpy()
        return np.where(long, v > 0, v < 0) if strict else np.where(long, v >= 0, v <= 0)

    bd = ev.breadth_d1.fillna(0.5).to_numpy()
    f = {
        "none": np.ones(len(ev), bool),
        "btc_ema200": side("btc_d1_200", True),
        "btc_weekly": side("btc_weekly"),
        "coin_ema200": side("coin_d1_200"),
        "breadth_1d": np.where(long, bd > 0.5, bd < 0.5),
        "btc4h": side("btc_trend_4h"),
    }
    f["btc_ema200+weekly"] = f["btc_ema200"] & f["btc_weekly"]
    f["btc_ema200+coin_ema200"] = f["btc_ema200"] & f["coin_ema200"]
    f["longterm_all"] = f["btc_ema200"] & f["btc_weekly"] & f["coin_ema200"] & f["breadth_1d"]
    f["longterm_all+btc4h"] = f["longterm_all"] & f["btc4h"]
    return f


def summary(r: np.ndarray) -> dict:
    r = r[~np.isnan(r)]
    if len(r) == 0:
        return dict(n=0, win=np.nan, avgR=np.nan, totR=0.0, dd=0.0)
    eq = np.cumsum(r)
    return dict(n=len(r), win=round(100 * (r > 0).mean(), 1), avgR=round(r.mean(), 3),
                totR=round(r.sum(), 1), dd=round((np.maximum.accumulate(eq) - eq).max(), 1))


def main() -> None:
    ev = pd.read_pickle("data/events.pkl")
    ev = ev[ev.bars_since_break <= 3].sort_values("t").reset_index(drop=True)
    split = ev.t.quantile(0.6)
    test = (ev.t >= split).to_numpy()
    rr_planned = ((ev.target - ev.entry).abs() / (ev.entry - ev.stop).abs()).to_numpy()
    filters = trend_filters(ev)
    pd.set_option("display.width", 220)

    sims = {mode: simulate(ev, mode, "pattern", ("m", 1.0)) for mode in ("close", "retest")}
    rows = []
    for mode, (fname, fmask), min_rr in itertools.product(sims, filters.items(), [0, 1.0, 1.5, 2.0]):
        base = fmask & (rr_planned >= min_rr) if mode == "close" else fmask
        for kind in ["ALL"] + sorted(ev.kind.unique()):
            m = base if kind == "ALL" else base & (ev.kind == kind).to_numpy()
            a, b = summary(sims[mode][m & ~test]), summary(sims[mode][m & test])
            rows.append(dict(entry=mode, filter=fname, min_rr=min_rr, kind=kind,
                             **{f"{k}_old": v for k, v in a.items()},
                             **{f"{k}_new": v for k, v in b.items()}))
    res = pd.DataFrame(rows)
    res.to_pickle("data/standard.pkl")

    print(f"{len(ev)} breakouts. older: before {pd.to_datetime(split, unit='s'):%Y-%m-%d}\n")
    print("== All patterns together, textbook stop/target ==")
    allp = res[(res.kind == "ALL") & ((res.entry == "retest") & (res.min_rr == 0) | (res.entry == "close"))]
    cols = ["entry", "filter", "min_rr", "n_old", "win_old", "avgR_old", "totR_old", "dd_old",
            "n_new", "win_new", "avgR_new", "totR_new", "dd_new"]
    print(allp[cols].sort_values("avgR_old", ascending=False).head(20).to_string(index=False))

    print("\n== Per pattern, no filter, breakout entry ==")
    base = res[(res.entry == "close") & (res["filter"] == "none") & (res.min_rr == 0) & (res.kind != "ALL")]
    print(base[["kind"] + cols[3:]].to_string(index=False))
    print("\n== Per pattern, retest entry, long-term filter + BTC 4h ==")
    base = res[(res.entry == "retest") & (res["filter"] == "longterm_all+btc4h") & (res.min_rr == 0) & (res.kind != "ALL")]
    print(base[["kind"] + cols[3:]].to_string(index=False))


if __name__ == "__main__":
    main()
