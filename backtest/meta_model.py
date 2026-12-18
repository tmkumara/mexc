"""Meta-label model: predict whether a signal wins (R > 0) from its context,
then trade only signals with a high predicted chance.

Trained on the older 60% only. The probability cut-off is chosen inside the
older data (train on its first 2/3, validate on its last 1/3), then the model
is refit on all older data and checked once on the newer 40%.

    python -m backtest.meta_model
"""

import lightgbm as lgb
import numpy as np
import pandas as pd

from backtest.ablation import load, prior_ok
from backtest.experiment import simulate
from backtest.standard import summary, trend_filters

CTX = ["breadth", "avg_rsi", "avg_rsi_chg", "btc_trend_4h", "btc_ret_6", "btc_trend_1d", "btc_d1_200",
       "btc_weekly", "breadth_d1", "coin_d1", "coin_d1_200"]
SIGNED = ["btc_trend_4h", "btc_ret_6", "btc_trend_1d", "btc_d1_200", "btc_weekly", "coin_d1", "coin_d1_200",
          "avg_rsi_chg"]
PARAMS = dict(n_estimators=300, learning_rate=0.03, num_leaves=15, min_child_samples=40,
              subsample=0.8, subsample_freq=1, colsample_bytree=0.8, reg_lambda=1.0, verbose=-1)


def features(ev: pd.DataFrame, pattern: bool) -> pd.DataFrame:
    sg = np.where(ev.side == "long", 1.0, -1.0)
    X = pd.DataFrame(index=ev.index)
    X["long"] = (sg > 0).astype(float)
    for c in CTX:
        X[c] = ev[c].astype(float) * (sg if c in SIGNED else 1.0)
    X["breadth_side"] = (ev.breadth.fillna(0.5) - 0.5) * sg
    X["breadth_d1_side"] = (ev.breadth_d1.fillna(0.5) - 0.5) * sg
    X["risk_atr"] = (ev.entry - ev.stop).abs() / ev.atr
    if pattern:
        for c in ["score", "width", "vol_ratio", "rsi", "rsi_min20", "rsi_max20", "prior_up", "prior_down",
                  "height_atr", "yr_pos"]:
            X[c] = ev[c].astype(float)
        X["rr_planned"] = (ev.target - ev.entry).abs() / (ev.entry - ev.stop).abs()
        X["kind"] = ev.kind.astype("category")
    return X


def pick_threshold(p, r, min_n):
    best = (0.5, -9)
    for th in np.arange(0.40, 0.80, 0.02):
        m = p >= th
        if m.sum() >= min_n and r[m].mean() > best[1]:
            best = (round(th, 2), r[m].mean())
    return best[0]


def evaluate(name, ev, r, X, base_mask, split, rows, min_n=60):
    ok = ~np.isnan(r)
    old = (ev.t < split).to_numpy() & ok
    new = (ev.t >= split).to_numpy() & ok
    y = (r > 0).astype(int)
    old_idx = np.flatnonzero(old)
    cut = old_idx[int(len(old_idx) * 2 / 3)]
    tr, va = old & (np.arange(len(ev)) < cut), old & (np.arange(len(ev)) >= cut)
    m1 = lgb.LGBMClassifier(**PARAMS).fit(X[tr], y[tr])
    pv = m1.predict_proba(X[va])[:, 1]
    th = pick_threshold(pv, r[va], min_n)
    m2 = lgb.LGBMClassifier(**PARAMS).fit(X[old], y[old])
    pn = np.full(len(ev), np.nan)
    pn[new] = m2.predict_proba(X[new])[:, 1]
    for label, mask in [(f"{name}: all signals", new),
                        (f"{name}: rule filters", new & base_mask),
                        (f"{name}: model p>={th}", new & (pn >= th)),
                        (f"{name}: model p>={th} + rule filters", new & (pn >= th) & base_mask),
                        (f"{name}: model top 30%", new & (pn >= np.nanquantile(pn, 0.7)))]:
        s = summary(r[mask])
        rows.append(dict(variant=label, n_new=s["n"], win_new=s["win"], R_new=s["avgR"], totR_new=s["totR"],
                         dd_new=s["dd"]))
    imp = pd.Series(m2.feature_importances_, index=X.columns).sort_values(ascending=False)
    return imp


def main() -> None:
    pd.set_option("display.width", 200)
    split = load("base").t.quantile(0.6)
    rows = []

    pe = load("pct_checks")
    r = simulate(pe, "retest", "pattern", ("m", 1.0))
    long = (pe.side == "long").to_numpy()
    final = trend_filters(pe)["longterm_all+btc4h"] & prior_ok(pe, 0.5) & np.where(long, pe.yr_pos > 1 / 3,
                                                                                     pe.yr_pos < 2 / 3)
    imp_p = evaluate("PATTERN", pe, r, features(pe, True), final, split, rows)

    ev = pd.read_pickle("data/events_no_pattern.pkl")
    ev = ev[ev.strategy == "rsi_dip"].reset_index(drop=True)
    r2 = simulate(ev, "close", 2.0, ("a", 4.0))
    rule = trend_filters(ev)["longterm_all+btc4h"] & (ev.side == "short").to_numpy()
    imp_r = evaluate("RSI DIP", ev, r2, features(ev, False), rule, split, rows)

    res = pd.DataFrame(rows)
    print("== Newer 40% only (never used for training or the cut-off) ==")
    print(res.to_string(index=False))
    res.to_csv("backtest/reports/meta_model.csv", index=False)
    print("\nTop pattern features:", imp_p.head(10).to_dict())
    print("Top RSI dip features:", imp_r.head(8).to_dict())



def ranker(ev, r, X, rule, split, seeds=range(5)):
    """Model trained only on signals that already pass the rules, used to rank
    them. Cut-offs = quantiles of the model's in-sample older predictions, so
    nothing from the newer data is used."""
    ok = ~np.isnan(r) & rule
    old = ok & (ev.t < split).to_numpy()
    new = ok & (ev.t >= split).to_numpy()
    out = []
    for q in (0.0, 0.3, 0.5):
        res = []
        for sd in seeds:
            p = dict(PARAMS, n_estimators=150, min_child_samples=20, random_state=sd)
            m = lgb.LGBMClassifier(**p).fit(X[old], (r[old] > 0).astype(int))
            po = m.predict_proba(X[old])[:, 1]
            th = np.quantile(po, q) if q else -1
            pn = m.predict_proba(X[new])[:, 1]
            res.append(summary(r[new][pn >= th]))
        out.append(dict(keep=f"top {100 - int(q * 100)}%", n=np.mean([x["n"] for x in res]),
                        win=np.mean([x["win"] for x in res]).round(1),
                        avgR=np.mean([x["avgR"] for x in res]).round(3),
                        dd=np.mean([x["dd"] for x in res]).round(1)))
    return pd.DataFrame(out)


def main_ranker() -> None:
    split = load("base").t.quantile(0.6)
    pe = load("pct_checks")
    r = simulate(pe, "retest", "pattern", ("m", 1.0))
    long = (pe.side == "long").to_numpy()
    final = trend_filters(pe)["longterm_all+btc4h"] & prior_ok(pe, 0.5) & np.where(long, pe.yr_pos > 1 / 3,
                                                                                     pe.yr_pos < 2 / 3)
    print("== PATTERN, rule-passing signals ranked by model, newer 40% (avg of 5 seeds) ==")
    print(ranker(pe, r, features(pe, True), final, split).to_string(index=False))
    ev = pd.read_pickle("data/events_no_pattern.pkl")
    ev = ev[ev.strategy == "rsi_dip"].reset_index(drop=True)
    r2 = simulate(ev, "close", 2.0, ("a", 4.0))
    rule = trend_filters(ev)["longterm_all+btc4h"] & (ev.side == "short").to_numpy()
    print("== RSI DIP shorts, ranked by model, newer 40% ==")
    print(ranker(ev, r2, features(ev, False), rule, split).to_string(index=False))


if __name__ == "__main__":
    main()
    main_ranker()
