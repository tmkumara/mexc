"""Pick one setting per pattern using ONLY the older 60% of data (win >= 85%,
positive average R), then report how the picks did on the newer 40%.

    python -m backtest.playbook   (after backtest.events and backtest.experiment)
"""

import json

import numpy as np
import pandas as pd

from backtest.experiment import simulate


def filt_mask(ev, name):
    long = (ev.side == "long").to_numpy()
    f = {
        "none": np.ones(len(ev), bool),
        "btc4h": np.where(long, ev.btc_trend_4h >= 0, ev.btc_trend_4h <= 0),
        "btc4h_strict": np.where(long, ev.btc_trend_4h > 0, ev.btc_trend_4h < 0),
        "btc1d": np.where(long, ev.btc_trend_1d >= 0, ev.btc_trend_1d <= 0),
        "coin1d": np.where(long, ev.coin_d1 > 0, ev.coin_d1 < 0),
        "breadth": np.where(long, ev.breadth > 0.5, ev.breadth < 0.5),
    }
    f["btc4h+coin1d"] = f["btc4h"] & f["coin1d"]
    f["btc4h+breadth"] = f["btc4h"] & f["breadth"]
    f["btc4h+btc1d+coin1d"] = f["btc4h"] & f["btc1d"] & f["coin1d"]
    f["all"] = f["btc4h+btc1d+coin1d"] & f["breadth"]
    return f[name]


def main(min_win=85.0, min_r=0.05, min_n=60):
    res = pd.read_pickle("data/experiment.pkl")
    ev = pd.read_pickle("data/events.pkl")
    ev = ev[ev.bars_since_break <= 3].reset_index(drop=True)
    split = ev.t.quantile(0.6)
    test = (ev.t >= split).to_numpy()

    picks = []
    cand = res[(res.kind != "all") & (res.n_tr >= min_n) & (res.win_tr >= min_win) & (res.R_tr >= min_r)]
    for kind, g in cand.groupby("kind"):
        picks.append(g.sort_values(["R_tr", "n_tr"], ascending=False).iloc[0])
    picks = pd.DataFrame(picks)

    trades = []
    for p in picks.itertuples():
        stop = p.stop if p.stop == "pattern" else float(p.stop)
        tp = (p.tp[0], float(p.tp[1:]))
        r = simulate(ev, p.entry, stop, tp)
        m = filt_mask(ev, p.filt) & (ev.kind == p.kind).to_numpy()
        if p.score != "any":
            m &= (ev.score >= int(p.score[1:])).to_numpy()
        if p.vol != "any":
            m &= (ev.vol_ratio >= 1.5).to_numpy()
        for i in np.flatnonzero(m & ~np.isnan(r)):
            trades.append(dict(t=ev.t[i], symbol=ev.symbol[i], kind=p.kind, side=ev.side[i], r=r[i], test=test[i]))
    tr = pd.DataFrame(trades).sort_values("t")

    cols = ["kind", "entry", "stop", "tp", "filt", "score", "vol", "n_tr", "win_tr", "R_tr", "n_te", "win_te", "R_te"]
    print("Picks (chosen on older data only):")
    print(picks[cols].round(2).to_string(index=False))
    for name, part in (("OLDER 60% (used to choose)", tr[~tr.test]), ("NEWER 40% (unseen)", tr[tr.test])):
        r = part.r.to_numpy()
        eq = np.cumsum(r)
        dd = (np.maximum.accumulate(eq) - eq).max() if len(eq) else 0
        days = (part.t.max() - part.t.min()) / 86400 if len(part) else 1
        print(f"\n{name}: {len(r)} trades, win {100 * (r > 0).mean():.1f}%, avg {r.mean():.3f}R, "
              f"total {r.sum():.1f}R, max drawdown {dd:.1f}R, {len(r) / days * 30:.0f} trades/month")
    picks[cols].to_json("backtest/reports/playbook_picks.json", orient="records", indent=1)


if __name__ == "__main__":
    main()
