"""Dynamic window: PIP rules on several window sizes at once (30-180 x 4h).

    python -m backtest.window_dynamic
"""

import numpy as np
import pandas as pd

from app import db
from backtest.ablation import load, prior_ok, row
from backtest.events import market_context
from backtest.experiment import simulate
from backtest.standard import summary, trend_filters
from backtest.window_backtest import collect

WINDOWS = [30, 42, 60, 84, 120, 180]


def main() -> None:
    pd.set_option("display.width", 220)
    try:
        ev = pd.read_pickle("data/events_window_dyn.pkl")
    except FileNotFoundError:
        conn = db.connect("data/history.db")
        ev = collect(conn, windows=WINDOWS, methods=("pip",))
        ev = ev.join(market_context(conn), on="t").sort_values("t").reset_index(drop=True)
        ev.to_pickle("data/events_window_dyn.pkl")
    split = load("base").t.quantile(0.6)
    test = (ev.t >= split).to_numpy()
    long = (ev.side == "long").to_numpy()
    gate = trend_filters(ev)["longterm_all+btc4h"]
    year_ok = np.where(long, ev.yr_pos > 1 / 3, ev.yr_pos < 2 / 3)
    full = gate & year_ok & prior_ok(ev, 0.5)

    pe = load("pct_checks")
    rp = simulate(pe, "retest", "pattern", ("m", 1.0))
    pl = (pe.side == "long").to_numpy()
    pg = trend_filters(pe)["longterm_all+btc4h"]
    pfull = pg & prior_ok(pe, 0.5) & np.where(pl, pe.yr_pos > 1 / 3, pe.yr_pos < 2 / 3)
    rows = [row("ENGINE: final rules, retest", rp, pfull, (pe.t >= split).to_numpy())]
    for entry in ("retest", "close"):
        r = simulate(ev, entry, "pattern", ("m", 1.0))
        rows.append(row(f"DYN PIP: no filter, {entry}", r, np.ones(len(ev), bool), test))
        rows.append(row(f"DYN PIP: gate, {entry}", r, gate, test))
        rows.append(row(f"DYN PIP: final rules, {entry}", r, full, test))
        if entry == "retest":
            rr = r
    print("== Older 60% vs newer 40% ==")
    res = pd.DataFrame(rows)
    print(res.to_string(index=False))
    res.to_csv("backtest/reports/window_dynamic.csv", index=False)

    sel = full & ~np.isnan(rr)
    tr = ev[sel].assign(r=rr[sel])
    for col in ("window", "kind", "side"):
        g = tr.groupby(col).r
        print(f"\n== DYN PIP final rules, retest, by {col} (whole period) ==")
        print(pd.DataFrame({"trades": g.size(), "win%": g.apply(lambda x: round(100 * (x > 0).mean(), 1)),
                            "avg_R": g.mean().round(3)}).to_string())
    print("whole:", summary(tr.r.to_numpy()))
    # Combined with the engine: does adding dynamic-PIP trades help?
    both_new = np.concatenate([rp[pfull & (pe.t >= split).to_numpy()], rr[full & test]])
    both_old = np.concatenate([rp[pfull & (pe.t < split).to_numpy()], rr[full & ~test]])
    print("\nENGINE + DYN PIP together  older:", summary(both_old), " newer:", summary(both_new))


if __name__ == "__main__":
    main()
