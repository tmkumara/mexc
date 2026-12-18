"""Find stop / target settings that reach an 85%+ win rate on the final rules
(pivot engine, long-term + BTC 4h gate, prior trend, yearly position), chosen
on the older 60% and checked on the newer 40%.

    python -m backtest.high_winrate
"""

import itertools

import numpy as np
import pandas as pd

from backtest.ablation import load, prior_ok
from backtest.experiment import simulate
from backtest.standard import summary, trend_filters


def main() -> None:
    pd.set_option("display.width", 220)
    split = load("base").t.quantile(0.6)
    ev = load("pct_checks")
    test = (ev.t >= split).to_numpy()
    long = (ev.side == "long").to_numpy()
    yp = ev.yr_pos.to_numpy()
    gate = trend_filters(ev)["longterm_all+btc4h"]
    final = gate & prior_ok(ev, 0.5) & np.where(long, yp > 1 / 3, yp < 2 / 3)
    sides = {"both": final, "short only": final & ~long}
    rows = []
    for entry, stop, tp in itertools.product(
            ("retest", "close"), ("pattern", 2.0, 3.0, 4.0),
            [("m", x) for x in (0.15, 0.25, 0.35, 0.5)] + [("a", x) for x in (0.5, 0.75, 1.0)]):
        r = simulate(ev, entry, stop, tp)
        for sname, m in sides.items():
            a, b = summary(r[m & ~test]), summary(r[m & test])
            rows.append(dict(entry=entry, stop=stop, tp=f"{tp[1]}x{'move' if tp[0] == 'm' else 'ATR'}",
                             side=sname, n_old=a["n"], win_old=a["win"], R_old=a["avgR"],
                             n_new=b["n"], win_new=b["win"], R_new=b["avgR"], tot_new=b["totR"], dd_new=b["dd"]))
    res = pd.DataFrame(rows)
    res.to_csv("backtest/reports/high_winrate.csv", index=False)
    ok = res[(res.win_old >= 85) & (res.R_old > 0)].sort_values("R_old", ascending=False)
    print("== Settings with 85%+ win and positive R on OLDER data (then see NEWER) ==")
    print(ok.head(25).to_string(index=False))


if __name__ == "__main__":
    main()
