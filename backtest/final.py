"""Full backtest of the kept rules over the whole 2 years.

Kept (each improved average R on both the older and newer data):
  - double top/bottom % checks (pct_checks)
  - prior trend into the pattern >= 0.5x (and 1x) pattern height
  - yearly-range position: longs not in the bottom third, shorts not in the top third
Plus: retest entry, textbook stop, measured-move target, long-term + BTC 4h gate.

    python -m backtest.final
"""

import numpy as np
import pandas as pd

from backtest.ablation import load, prior_ok, row
from backtest.experiment import simulate
from backtest.standard import summary, trend_filters


def main() -> None:
    pd.set_option("display.width", 200)
    split = load("base").t.quantile(0.6)
    ev = load("pct_checks")
    test = (ev.t >= split).to_numpy()
    r = simulate(ev, "retest", "pattern", ("m", 1.0))
    long = (ev.side == "long").to_numpy()
    yp = ev.yr_pos.to_numpy()
    gate = trend_filters(ev)["longterm_all+btc4h"]
    year_ok = np.where(long, yp > 1 / 3, yp < 2 / 3)

    variants = {
        "previous best (base events, gate only)": None,
        "kept rules, prior >= 0.5x": gate & prior_ok(ev, 0.5) & year_ok,
        "kept rules, prior >= 1x": gate & prior_ok(ev, 1.0) & year_ok,
    }
    base = load("base")
    rb = simulate(base, "retest", "pattern", ("m", 1.0))
    rows = [row("previous best (base events, gate only)", rb, trend_filters(base)["longterm_all+btc4h"],
                (base.t >= split).to_numpy())]
    for name, m in list(variants.items())[1:]:
        rows.append(row(name, r, m, test))
    print("== Older 60% vs newer 40% ==")
    print(pd.DataFrame(rows).to_string(index=False))

    final = variants["kept rules, prior >= 0.5x"]
    sel = final & ~np.isnan(r)
    tr = pd.DataFrame({"t": ev.t[sel], "kind": ev.kind[sel], "side": ev.side[sel], "r": r[sel],
                       "symbol": ev.symbol[sel]}).sort_values("t")
    whole = summary(tr.r.to_numpy())
    days = (tr.t.max() - tr.t.min()) / 86400
    print(f"\n== Whole 2 years, final rules ==\n{whole['n']} trades ({whole['n'] / days * 30:.0f}/month), "
          f"win {whole['win']}%, avg {whole['avgR']}R, total {whole['totR']}R, max drawdown {whole['dd']}R")

    g = tr.groupby("kind").r
    print("\n== Per pattern (whole period) ==")
    print(pd.DataFrame({"trades": g.size(), "win%": g.apply(lambda x: round(100 * (x > 0).mean(), 1)),
                        "avg_R": g.mean().round(3), "total_R": g.sum().round(1)})
          .sort_values("avg_R", ascending=False).to_string())
    g = tr.groupby("side").r
    print("\n== Per side ==")
    print(pd.DataFrame({"trades": g.size(), "win%": g.apply(lambda x: round(100 * (x > 0).mean(), 1)),
                        "avg_R": g.mean().round(3), "total_R": g.sum().round(1)}).to_string())
    tr["quarter"] = pd.to_datetime(tr.t, unit="s").dt.to_period("Q")
    g = tr.groupby("quarter").r
    print("\n== Per quarter ==")
    print(pd.DataFrame({"trades": g.size(), "win%": g.apply(lambda x: round(100 * (x > 0).mean(), 1)),
                        "avg_R": g.mean().round(3), "total_R": g.sum().round(1)}).to_string())
    tr.to_csv("data/final_trades.csv", index=False)


if __name__ == "__main__":
    main()
