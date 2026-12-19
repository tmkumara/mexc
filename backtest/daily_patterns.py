"""Pattern engine on 1D candles, 4 years, compared with 4h.

Same engine, rules and simulation (retest or close entry, textbook stop,
measured-move target, 30-bar max hold = 30 days, 0.1% fees). Market context
for a daily candle is taken at its close (the 4h bar that ends with it).

    python -m backtest.daily_patterns
"""

import numpy as np
import pandas as pd

from app import db
from backtest.ablation import load, prior_ok
from backtest.events import D1, H4, collect, market_context
from backtest.experiment import simulate
from backtest.regime import regimes
from backtest.standard import summary, trend_filters
from app.patterns.detectors import Params


def daily_events() -> pd.DataFrame:
    try:
        return pd.read_pickle("data/events_1d.pkl")
    except FileNotFoundError:
        pass
    conn = db.connect("data/history.db")
    ev = collect(conn, Params(pct_checks=True), tf="1d")
    ctx = market_context(conn)
    ev = ev.merge(ctx, left_on=ev.t + D1 - H4, right_index=True, how="left")
    ev = ev[ev.bars_since_break <= 3].sort_values("t").reset_index(drop=True)
    ev.to_pickle("data/events_1d.pkl")
    return ev


def table(ev, r, label):
    long = (ev.side == "long").to_numpy()
    yp = ev.yr_pos.to_numpy()
    kept = prior_ok(ev, 0.5) & np.where(long, yp > 1 / 3, yp < 2 / 3)
    f = trend_filters(ev)
    reg = regimes(ev)["strict"]
    year = pd.to_datetime(ev.t, unit="s").dt.year.to_numpy()
    rows = []
    for fname, m in [("no filter", np.ones(len(ev), bool)), ("gate", f["longterm_all+btc4h"]),
                     ("gate + kept rules", f["longterm_all+btc4h"] & kept), ("strict regime + kept", reg & kept)]:
        for side in ("both", "long", "short"):
            sm = m & (np.ones(len(ev), bool) if side == "both" else (ev.side == side).to_numpy())
            s = summary(r[sm])
            row = dict(tf=label, filter=fname, side=side, n=s["n"], win=s["win"], avgR=s["avgR"], totR=s["totR"],
                       dd=s["dd"])
            for y in sorted(set(year)):
                sy = summary(r[sm & (year == y)])
                row[str(y)] = f"{sy['n']}/{sy['avgR']:+.2f}" if sy["n"] else "-"
            rows.append(row)
    return rows


def main() -> None:
    pd.set_option("display.width", 240)
    d = daily_events()
    h = load("pct_checks")
    rows = []
    for entry in ("retest", "close"):
        rd = simulate(d, entry, "pattern", ("m", 1.0))
        rh = simulate(h, entry, "pattern", ("m", 1.0))
        for x in table(d, rd, "1D") + table(h, rh, "4h"):
            rows.append(dict(entry=entry, **x))
    res = pd.DataFrame(rows)
    res.to_csv("backtest/reports/daily_patterns.csv", index=False)
    print(res.to_string(index=False))
    rd = simulate(d, "retest", "pattern", ("m", 1.0))
    sel = ~np.isnan(rd) & trend_filters(d)["longterm_all+btc4h"]
    g = pd.DataFrame({"kind": d.kind[sel], "r": rd[sel]}).groupby("kind").r
    print("\n1D per pattern (gate, retest):")
    print(pd.DataFrame({"n": g.size(), "win%": g.apply(lambda x: round(100 * (x > 0).mean(), 1)),
                        "avgR": g.mean().round(3)}).sort_values("avgR", ascending=False).to_string())
    print("1D events:", len(d), "span", pd.to_datetime(d.t.min(), unit="s"), "->", pd.to_datetime(d.t.max(), unit="s"))


if __name__ == "__main__":
    main()
