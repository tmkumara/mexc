"""1D chart as a context filter for 4h pattern signals (4 years).

Daily features of the coin, as known at the 4h signal's close (last closed
daily candle): RSI(14), distance below/above EMA20 in daily ATRs, 5-day return,
and whether a daily pattern broke out in the same direction in the last 5 days.

    python -m backtest.daily_context
"""

import numpy as np
import pandas as pd

from app import db
from app.indicators import atr as atr_fn, rsi
from backtest.ablation import load, prior_ok
from backtest.daily_patterns import daily_events
from backtest.events import D1, H4, ema
from backtest.experiment import simulate
from backtest.regime import regimes
from backtest.standard import summary, trend_filters


def daily_features(conn, ev: pd.DataFrame, dev: pd.DataFrame) -> pd.DataFrame:
    out = pd.DataFrame(index=ev.index, columns=["d_rsi", "d_ext", "d_ret5", "d_brk_short", "d_brk_long"], dtype=float)
    for s, idx in ev.groupby("symbol").groups.items():
        d = db.load_candles(conn, s, "1d", limit=100_000)
        if len(d) < 30:
            continue
        a = pd.Series(np.asarray(atr_fn(d), float), index=d.index)
        f = pd.DataFrame({"d_rsi": rsi(d.close), "d_ext": (d.close - ema(d.close, 20)) / a,
                          "d_ret5": d.close / d.close.shift(5) - 1}, index=d.index)
        f.index = f.index + D1  # known at the daily close
        when = ev.loc[idx, "t"].to_numpy() + H4
        got = f.reindex(when, method="ffill")
        out.loc[idx, ["d_rsi", "d_ext", "d_ret5"]] = got.to_numpy()
        de = dev[dev.symbol == s]
        for side, col in (("short", "d_brk_short"), ("long", "d_brk_long")):
            bt = np.sort(de[de.side == side].t.to_numpy() + D1)  # daily breakout known at that close
            if len(bt) == 0:
                out.loc[idx, col] = 0.0
                continue
            k = np.searchsorted(bt, when, side="right")
            last = np.where(k > 0, bt[np.maximum(k - 1, 0)], -10**12)
            out.loc[idx, col] = ((when - last) <= 5 * D1).astype(float)
    return out


def main() -> None:
    pd.set_option("display.width", 220)
    conn = db.connect("data/history.db")
    ev = load("pct_checks")
    ev = pd.concat([ev, daily_features(conn, ev, daily_events())], axis=1)
    r = simulate(ev, "retest", "pattern", ("m", 1.0))
    long = (ev.side == "long").to_numpy()
    short = ~long
    yp = ev.yr_pos.to_numpy()
    kept = prior_ok(ev, 0.5) & np.where(long, yp > 1 / 3, yp < 2 / 3)
    bases = {"strict bear shorts": regimes(ev)["strict"] & kept & short,
             "gate shorts": trend_filters(ev)["longterm_all+btc4h"] & kept & short}
    dr, dx, d5 = ev.d_rsi.to_numpy(float), ev.d_ext.to_numpy(float), ev.d_ret5.to_numpy(float)
    bs = ev.d_brk_short.to_numpy(float) > 0
    filters = {
        "none": np.ones(len(ev), bool),
        "daily RSI > 30": dr > 30,
        "daily RSI > 35": dr > 35,
        "daily RSI 35-60": (dr > 35) & (dr < 60),
        "not > 2 ATR below EMA20": dx > -2,
        "not > 1.5 ATR below EMA20": dx > -1.5,
        "5-day drop < 15%": d5 > -0.15,
        "5-day drop < 10%": d5 > -0.10,
        "no daily breakdown in 5 days": ~bs,
        "daily breakdown in 5 days (only)": bs,
        "RSI>30 + not >2 ATR below EMA20": (dr > 30) & (dx > -2),
    }
    year = pd.to_datetime(ev.t, unit="s").dt.year.to_numpy()
    split = ev.t.quantile(0.6)
    old = (ev.t < split).to_numpy()
    rows = []
    for bname, b in bases.items():
        for fname, f in filters.items():
            m = b & f
            a, o, n = summary(r[m]), summary(r[m & old]), summary(r[m & ~old])
            row = dict(base=bname, filter=fname, n=a["n"], win=a["win"], avgR=a["avgR"], totR=a["totR"], dd=a["dd"],
                       old=f"{o['n']}/{o['avgR']:+.2f}" if o["n"] else "-", new=f"{n['n']}/{n['avgR']:+.2f}" if n["n"] else "-")
            for y in (2023, 2024, 2025, 2026):
                s = summary(r[m & (year == y)])
                row[str(y)] = f"{s['n']}/{s['avgR']:+.2f}" if s["n"] else "-"
            rows.append(row)
    res = pd.DataFrame(rows)
    res.to_csv("backtest/reports/daily_context.csv", index=False)
    print(res.to_string(index=False))


if __name__ == "__main__":
    main()
