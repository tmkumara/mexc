"""Regime-only trading on 4 years: longs only in a bull regime, shorts only in
a bear regime, flat otherwise. Pattern engine signals with the kept rules
(prior trend, yearly position), several entry / exit settings, per year.

    python -m backtest.regime
"""

import itertools

import numpy as np
import pandas as pd

from backtest.ablation import load, prior_ok
from backtest.experiment import simulate
from backtest.standard import summary, trend_filters


def regimes(ev: pd.DataFrame) -> dict[str, np.ndarray]:
    long = (ev.side == "long").to_numpy()
    f = trend_filters(ev)
    bd = ev.breadth_d1.fillna(0.5).to_numpy()
    strict_bull = (ev.btc_d1_200 > 0) & (ev.btc_weekly > 0) & (ev.coin_d1_200 > 0) & (ev.btc_trend_4h > 0)
    strict_bear = (ev.btc_d1_200 < 0) & (ev.btc_weekly < 0) & (ev.coin_d1_200 < 0) & (ev.btc_trend_4h < 0)
    return {
        "gate (current)": f["longterm_all+btc4h"],
        "strict": np.where(long, strict_bull & (bd > 0.6), strict_bear & (bd < 0.4)),
        "strict, no 4h": np.where(long, (ev.btc_d1_200 > 0) & (ev.btc_weekly > 0) & (ev.coin_d1_200 > 0) & (bd > 0.6),
                                  (ev.btc_d1_200 < 0) & (ev.btc_weekly < 0) & (ev.coin_d1_200 < 0) & (bd < 0.4)),
    }


def main() -> None:
    pd.set_option("display.width", 230)
    ev = load("pct_checks")
    long = (ev.side == "long").to_numpy()
    yp = ev.yr_pos.to_numpy()
    kept = prior_ok(ev, 0.5) & np.where(long, yp > 1 / 3, yp < 2 / 3)
    year = pd.to_datetime(ev.t, unit="s").dt.year.to_numpy()
    years = sorted(set(year))
    rows = []
    for (entry, tp), (rname, reg) in itertools.product(
            [("retest", 1.0), ("retest", 0.5), ("close", 1.0), ("close", 0.5)], regimes(ev).items()):
        r = simulate(ev, entry, "pattern", ("m", tp))
        for side in ("long", "short"):
            m = kept & reg & (ev.side == side).to_numpy()
            row = dict(side=side, regime=rname, entry=entry, tp=f"{tp}x move", **{
                k: v for k, v in summary(r[m]).items() if k in ("n", "win", "avgR")})
            for y in years:
                s = summary(r[m & (year == y)])
                row[str(y)] = f"{s['n']}/{s['avgR']:+.2f}" if s["n"] else "-"
            rows.append(row)
    res = pd.DataFrame(rows)
    res.to_csv("backtest/reports/regime.csv", index=False)
    for side in ("long", "short"):
        print(f"\n== {side.upper()} (cells: trades/avg R) ==")
        print(res[res.side == side].sort_values("avgR", ascending=False).to_string(index=False))
    print("\nBTC regime share of 4h bars by year (bull / bear / mixed):")
    b = ev.drop_duplicates("t").assign(y=year[~ev.duplicated("t").to_numpy()])
    bull = (b.btc_d1_200 > 0) & (b.btc_weekly > 0)
    bear = (b.btc_d1_200 < 0) & (b.btc_weekly < 0)
    print(pd.DataFrame({"bull": bull, "bear": bear, "y": b.y}).groupby("y").mean().round(2))


if __name__ == "__main__":
    main()
