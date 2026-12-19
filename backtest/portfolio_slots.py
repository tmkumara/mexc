"""Portfolio with N slots: first-come vs model-ranked slot picking.

Model scores are walk-forward: each month's signals are scored by a model
trained only on rule-passing signals that closed before that month (at least
MIN_TRAIN trades; before that every signal gets 0.5, i.e. first-come).

    python -m backtest.portfolio_slots
"""

import lightgbm as lgb
import numpy as np
import pandas as pd

from backtest.ablation import load, prior_ok
from backtest.events import H4
from backtest.meta_model import PARAMS, features
from backtest.portfolio import simulate_timed
from backtest.standard import trend_filters

MIN_TRAIN = 120


def walk_forward(sub: pd.DataFrame, X: pd.DataFrame, res: np.ndarray) -> np.ndarray:
    r, b = res[:, 0], res[:, 2]
    t_out = sub.t.to_numpy() + (np.nan_to_num(b) + 2) * H4
    p = np.full(len(sub), 0.5)
    months = pd.to_datetime(sub.t, unit="s").dt.to_period("M")
    for mth in months.unique():
        start = mth.start_time.value // 10**9
        tr = (~np.isnan(r)) & (t_out < start)
        idx = (months == mth).to_numpy()
        if tr.sum() < MIN_TRAIN:
            continue
        m = lgb.LGBMClassifier(**dict(PARAMS, n_estimators=150, min_child_samples=20)).fit(
            X[tr], (r[tr] > 0).astype(int))
        p[idx] = m.predict_proba(X[idx])[:, 1]
    return p


def trades() -> pd.DataFrame:
    parts = []
    pe = load("pct_checks")
    long = (pe.side == "long").to_numpy()
    m = trend_filters(pe)["longterm_all+btc4h"] & prior_ok(pe, 0.5) & np.where(long, pe.yr_pos > 1 / 3,
                                                                                 pe.yr_pos < 2 / 3)
    sub = pe[m].sort_values("t").reset_index(drop=True)
    res = simulate_timed(sub, "retest", "pattern", ("m", 1.0))
    p = walk_forward(sub, features(sub, True), res)
    parts.append(pd.DataFrame({"symbol": sub.symbol, "t": sub.t, "r": res[:, 0], "a": res[:, 1], "b": res[:, 2],
                               "p": p, "src": "pattern"}))
    ev = pd.read_pickle("data/events_no_pattern.pkl")
    m = (ev.strategy == "rsi_dip").to_numpy() & (ev.side == "short").to_numpy() & \
        trend_filters(ev)["longterm_all+btc4h"]
    sub = ev[m].sort_values("t").reset_index(drop=True)
    res = simulate_timed(sub, "close", 2.0, ("a", 4.0))
    p = walk_forward(sub, features(sub, False), res)
    parts.append(pd.DataFrame({"symbol": sub.symbol, "t": sub.t, "r": res[:, 0], "a": res[:, 1], "b": res[:, 2],
                               "p": p, "src": "rsi_dip"}))
    tr = pd.concat(parts).dropna(subset=["r"])
    tr["t_in"] = np.where(tr.src == "rsi_dip", tr.t + H4, tr.t + (tr.a + 1) * H4)
    tr["t_out"] = tr.t + (tr.b + 2) * H4
    return tr.reset_index(drop=True)


def run(tr, slots, risk, mode, min_p=0.0):
    order = ["t_in"] + (["p"] if mode == "model" else [])
    tr = tr.sort_values(order, ascending=[True] + ([False] if mode == "model" else []))
    open_, taken, eq, curve = [], [], 1.0, []
    for e in tr.itertuples(index=False):
        for o in sorted([o for o in open_ if o[0] <= e.t_in]):
            eq *= 1 + risk * o[1]
            curve.append((o[0], eq))
            open_.remove(o)
        if mode == "model" and e.p < min_p:
            continue
        if len(open_) >= slots or any(o[2] == e.symbol for o in open_):
            continue
        open_.append((e.t_out, e.r, e.symbol))
        taken.append(e)
    for o in sorted(open_):
        eq *= 1 + risk * o[1]
        curve.append((o[0], eq))
    return pd.DataFrame(taken), pd.DataFrame(curve, columns=["t", "equity"])


def yearly(c: pd.DataFrame) -> str:
    y = c.set_index(pd.to_datetime(c.t, unit="s")).equity.resample("YE").last().dropna()
    prev = y.shift().fillna(1.0)
    return " ".join(f"{k.year}:{v:+.0%}" for k, v in (y / prev - 1).items())


def main() -> None:
    pd.set_option("display.width", 220)
    tr = trades()
    start = tr[tr.p != 0.5].t.min()
    tr = tr[tr.t >= start]  # compare only where the walk-forward model is active
    rows = []
    for srcs in (("pattern",), ("rsi_dip",), ("pattern", "rsi_dip")):
        sub = tr[tr.src.isin(srcs)]
        for mode, min_p in (("first", 0), ("model", 0), ("model", 0.5), ("model", 0.55)):
            for risk in (0.02, 0.03):
                tk, c = run(sub, 3, risk, mode, min_p)
                yrs = (c.t.max() - c.t.min()) / (365 * 86400)
                f = c.equity.iloc[-1]
                pk = c.equity.cummax()
                rows.append(dict(sources="+".join(srcs), pick=mode if mode == "first" else f"model p>={min_p}",
                                 risk=f"{risk:.0%}", trades=len(tk), win=round(100 * (tk.r > 0).mean(), 1),
                                 avg_R=round(tk.r.mean(), 3), per_year=f"{f ** (1 / yrs) - 1:.0%}",
                                 total=f"{f - 1:.0%}", max_dd=f"{((pk - c.equity) / pk).max():.0%}",
                                 by_year=yearly(c)))
    res = pd.DataFrame(rows)
    print(res.to_string(index=False))
    res.to_csv("backtest/reports/portfolio_3slots.csv", index=False)
    print("model active from:", {s: str(pd.to_datetime(tr[(tr.src == s) & (tr.p != 0.5)].t.min(), unit="s"))
                                 for s in ("pattern", "rsi_dip")})
    print("period:", pd.to_datetime(tr.t_in.min(), unit="s"), "->", pd.to_datetime(tr.t_out.max(), unit="s"))


if __name__ == "__main__":
    main()
