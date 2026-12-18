"""Simple 5m / 15m scalping strategies with a fixed % take-profit (1.5% price
= 30% ROE at 20x) and fixed % stops, 20 liquid coins, last ~6 months.

Signals on closed candles, entry at that close. If a candle touches both stop
and target, the stop is assumed first. Fees: 0, 0.04% and 0.1% round trip.
Older 60% vs newer 40% by time.

    python -m backtest.fetch_scalp && python -m backtest.scalp
"""

import numpy as np
import pandas as pd

from app import db
from app.indicators import rsi
from backtest.events import ema

TP = 0.015
STOPS = (0.005, 0.0075, 0.01, 0.015)
FEES = (0.0, 0.0004, 0.001)
LEV = 20
MAX_HOLD = {"5m": 288, "15m": 96}  # 24 hours
COOLDOWN = 6


def signals(df: pd.DataFrame) -> dict[str, np.ndarray]:
    c, h, l, v = df.close, df.high, df.low, df.volume
    e20, e50, e200 = ema(c, 20), ema(c, 50), ema(c, 200)
    up, dn = (e50 > e200) & (c > e200), (e50 < e200) & (c < e200)
    out = {}
    out["ema_pullback"] = np.where(up & (l.rolling(3).min() <= e20) & (c > e20) & (c.shift() <= e20.shift()), 1,
                                   np.where(dn & (h.rolling(3).max() >= e20) & (c < e20) & (c.shift() >= e20.shift()), -1, 0))
    day = pd.to_datetime(df.index, unit="s").floor("D")
    tp_ = (h + l + c) / 3
    g = pd.Series(day, index=df.index)
    cum_pv = (tp_ * v).groupby(g.values).cumsum()
    cum_v = v.groupby(g.values).cumsum().replace(0, np.nan)
    vwap = cum_pv / cum_v
    dev = (c - vwap)
    sd = dev.rolling(100).std()
    r7 = rsi(c, 7)
    out["vwap_reversion"] = np.where((dev < -2 * sd) & (r7 < 20), 1, np.where((dev > 2 * sd) & (r7 > 80), -1, 0))
    hh, ll = h.rolling(48).max().shift(), l.rolling(48).min().shift()
    vol_ok = v > 2 * v.rolling(48).mean().shift()
    out["range_breakout"] = np.where(up & vol_ok & (c > hh), 1, np.where(dn & vol_ok & (c < ll), -1, 0))
    out["rsi_reversion"] = np.where(up & (r7 > 15) & (r7.shift() <= 15), 1,
                                    np.where(dn & (r7 < 85) & (r7.shift() >= 85), -1, 0))
    return out


def trade(high, low, close, t, side, stop_pct, hold):
    e = close[t]
    if side > 0:
        sl, tp = e * (1 - stop_pct), e * (1 + TP)
    else:
        sl, tp = e * (1 + stop_pct), e * (1 - TP)
    end = min(len(close), t + 1 + hold)
    for j in range(t + 1, end):
        if (side > 0 and low[j] <= sl) or (side < 0 and high[j] >= sl):
            return -stop_pct, j
        if (side > 0 and high[j] >= tp) or (side < 0 and low[j] <= tp):
            return TP, j
    if end <= t + 1:
        return np.nan, t
    return side * (close[end - 1] - e) / e, end - 1


def collect(conn) -> pd.DataFrame:
    syms = [r[0] for r in conn.execute("SELECT DISTINCT symbol FROM candles")]
    rows = []
    for tf in ("15m", "5m"):
        for s in syms:
            df = db.load_candles(conn, s, tf, limit=1_000_000)
            if len(df) < 1000:
                continue
            hi, lo, cl = (df[k].to_numpy(float) for k in ("high", "low", "close"))
            times = df.index.to_numpy()
            for name, sig in signals(df).items():
                last = -999
                for t in np.flatnonzero(sig):
                    if t < 300 or t - last < COOLDOWN:
                        continue
                    last = t
                    row = dict(tf=tf, strategy=name, symbol=s, t=int(times[t]), side=int(sig[t]))
                    for sp in STOPS:
                        r, j = trade(hi, lo, cl, t, sig[t], sp, MAX_HOLD[tf])
                        row[f"r_{sp}"] = r
                        row[f"exit_{sp}"] = int(times[j])
                    rows.append(row)
    return pd.DataFrame(rows)


def stats(x: np.ndarray, days: float) -> dict:
    x = x[~np.isnan(x)]
    if not len(x):
        return dict(n=0)
    return dict(n=len(x), per_day=round(len(x) / days, 1), win=round(100 * (x > 0).mean(), 1),
                avg_roe=round(100 * LEV * x.mean(), 1))


def portfolio(tr: pd.DataFrame, sp: float, fee: float, slots=3, margin=0.10):
    """Each trade uses `margin` of equity at 20x; at most `slots` open; one per coin."""
    tr = tr.sort_values("t")
    eq, open_, n, curve = 1.0, [], 0, []
    for e in tr.itertuples(index=False):
        r = getattr(e, f"r_{str(sp).replace('.', '_')}")
        x = getattr(e, f"exit_{str(sp).replace('.', '_')}")
        for o in sorted([o for o in open_ if o[0] <= e.t]):
            eq *= 1 + margin * LEV * (o[1] - fee)
            curve.append((o[0], eq))
            open_.remove(o)
        if np.isnan(r) or len(open_) >= slots or any(o[2] == e.symbol for o in open_):
            continue
        open_.append((x, r, e.symbol))
        n += 1
    for o in sorted(open_):
        eq *= 1 + margin * LEV * (o[1] - fee)
        curve.append((o[0], eq))
    c = pd.DataFrame(curve, columns=["t", "equity"])
    pk = c.equity.cummax()
    return n, eq, ((pk - c.equity) / pk).max()


def main() -> None:
    pd.set_option("display.width", 230)
    try:
        ev = pd.read_pickle("data/events_scalp.pkl")
    except FileNotFoundError:
        ev = collect(db.connect("data/scalp.db"))
        ev.to_pickle("data/events_scalp.pkl")
    split = ev.t.quantile(0.6)
    days_old = (split - ev.t.min()) / 86400
    days_new = (ev.t.max() - split) / 86400
    rows = []
    for (tf, strat), g in ev.groupby(["tf", "strategy"]):
        old = (g.t < split).to_numpy()
        for sp in STOPS:
            r = g[f"r_{sp}"].to_numpy()
            for fee in FEES:
                a, b = stats(r[old] - fee, days_old), stats(r[~old] - fee, days_new)
                rows.append(dict(tf=tf, strategy=strat, stop=f"{sp:.2%}", fee=f"{fee:.2%}", n_old=a["n"],
                                 day_old=a.get("per_day"), win_old=a.get("win"), roe_old=a.get("avg_roe"),
                                 n_new=b["n"], day_new=b.get("per_day"), win_new=b.get("win"),
                                 roe_new=b.get("avg_roe")))
    res = pd.DataFrame(rows)
    res.to_csv("backtest/reports/scalp.csv", index=False)
    print(f"older {days_old:.0f} days, newer {days_new:.0f} days")
    print(res[res.fee == "0.00%"].to_string(index=False))
    ok = res[(res.roe_old > 0) & (res.roe_new > 0)].sort_values("roe_new", ascending=False)
    print("\n== avg ROE per trade positive on both periods ==")
    print(ok.to_string(index=False))

    ev.columns = [c.replace(".", "_") for c in ev.columns]
    print("\n== 3 slots, 10% margin per trade at 20x, whole period ==")
    prow = []
    for _, k in ok.drop_duplicates(["tf", "strategy", "stop"]).head(8).iterrows():
        sp = float(k["stop"].strip("%")) / 100
        g = ev[(ev.tf == k.tf) & (ev.strategy == k.strategy)]
        for fee in FEES:
            n, eq, dd = portfolio(g, sp, fee)
            months = (g.t.max() - g.t.min()) / (30 * 86400)
            prow.append(dict(tf=k.tf, strategy=k.strategy, stop=k["stop"], fee=f"{fee:.2%}", trades=n,
                             total=f"{eq - 1:.0%}", per_month=f"{eq ** (1 / months) - 1:.1%}", max_dd=f"{dd:.0%}"))
    print(pd.DataFrame(prow).to_string(index=False))


if __name__ == "__main__":
    main()
