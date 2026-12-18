"""Non-pattern 4h strategies with a fixed 1:2 risk/reward, same data, fees and
long-term + BTC 4h gate as the pattern tests. Older 60% vs newer 40%.

Strategies (signal on a closed 4h candle, entry at its close):
  pullback   trend (EMA50 > EMA200) + price dips to EMA20/50 and closes back beyond EMA20
  donchian   close beyond the last 20-candle high/low, in the EMA50/200 trend
  rsi_dip    trend up and RSI(14) crosses back above 35 (down: below 65)
  squeeze    Bollinger width at a 120-candle low, then close outside the band

Stop = k x ATR, target = 2k x ATR (1:2). Also tested: stop at the last swing.

    python -m backtest.no_pattern
"""

import numpy as np
import pandas as pd

from app import db
from app.indicators import atr as atr_fn, rsi
from backtest.ablation import load
from backtest.events import H4, PATH, coin_daily_trend, ema, market_context
from backtest.experiment import simulate
from backtest.standard import summary, trend_filters

COOLDOWN = 6


def signals(df: pd.DataFrame) -> dict[str, np.ndarray]:
    c, h, l = df.close, df.high, df.low
    e20, e50, e200 = ema(c, 20), ema(c, 50), ema(c, 200)
    up, dn = (e50 > e200) & (c > e200), (e50 < e200) & (c < e200)
    r = rsi(c)
    out = {}
    touch_l = (l.rolling(3).min() <= e50 * 1.0) | (l.rolling(3).min() <= e20)
    touch_s = (h.rolling(3).max() >= e50) | (h.rolling(3).max() >= e20)
    out["pullback"] = np.where(up & touch_l & (c > e20) & (c.shift() <= e20.shift()), 1,
                               np.where(dn & touch_s & (c < e20) & (c.shift() >= e20.shift()), -1, 0))
    hh, ll = h.rolling(20).max().shift(), l.rolling(20).min().shift()
    out["donchian"] = np.where(up & (c > hh) & (c.shift() <= hh.shift()), 1,
                               np.where(dn & (c < ll) & (c.shift() >= ll.shift()), -1, 0))
    out["rsi_dip"] = np.where(up & (r > 35) & (r.shift() <= 35), 1,
                              np.where(dn & (r < 65) & (r.shift() >= 65), -1, 0))
    sma, sd = c.rolling(20).mean(), c.rolling(20).std()
    width = (4 * sd / sma)
    sq = width.shift() <= width.rolling(120).min().shift() * 1.1
    sq = sq.rolling(6).max().astype(bool)
    out["squeeze"] = np.where(sq & (c > sma + 2 * sd) & (c.shift() <= (sma + 2 * sd).shift()), 1,
                              np.where(sq & (c < sma - 2 * sd) & (c.shift() >= (sma - 2 * sd).shift()), -1, 0))
    return out


def collect(conn) -> pd.DataFrame:
    syms = [r[0] for r in conn.execute("SELECT DISTINCT symbol FROM candles WHERE timeframe='4h'")]
    rows = []
    for s in syms:
        df = db.load_candles(conn, s, "4h", limit=100_000)
        if len(df) < 300:
            continue
        a = np.asarray(atr_fn(df), float)
        high, low, close = (df[k].to_numpy(float) for k in ("high", "low", "close"))
        times = df.index.to_numpy()
        n = len(close)
        d50, d200 = coin_daily_trend(conn, s, times + H4)
        for name, sig in signals(df).items():
            last = -999
            for t in np.flatnonzero(sig):
                if t < 200 or t >= n - 1 or t - last < COOLDOWN or not a[t] > 0:
                    continue
                last = t
                side = "long" if sig[t] > 0 else "short"
                lo10, hi10 = low[t - 10:t + 1].min(), high[t - 10:t + 1].max()
                swing_stop = lo10 - 0.2 * a[t] if side == "long" else hi10 + 0.2 * a[t]
                j1 = min(n, t + 1 + PATH)
                rows.append(dict(strategy=name, symbol=s, t=int(times[t]), side=side, entry=close[t],
                                 stop=swing_stop, trigger=close[t], target=close[t], atr=a[t],
                                 coin_d1=d50[t], coin_d1_200=d200[t],
                                 fut_line=np.full(j1 - t - 1, close[t]), fut_high=high[t + 1:j1].copy(),
                                 fut_low=low[t + 1:j1].copy(), fut_close=close[t + 1:j1].copy()))
    return pd.DataFrame(rows)


def main() -> None:
    pd.set_option("display.width", 220)
    try:
        ev = pd.read_pickle("data/events_no_pattern.pkl")
    except FileNotFoundError:
        conn = db.connect("data/history.db")
        ev = collect(conn).join(market_context(conn), on="t").sort_values("t").reset_index(drop=True)
        ev.to_pickle("data/events_no_pattern.pkl")
    split = load("base").t.quantile(0.6)
    test = (ev.t >= split).to_numpy()
    f = trend_filters(ev)
    rows = []
    for k in (1.0, 1.5, 2.0, 3.0):
        r = simulate(ev, "close", k, ("a", 2 * k))
        for strat in ev.strategy.unique():
            m = (ev.strategy == strat).to_numpy()
            for gname in ("none", "longterm_all+btc4h"):
                for side in ("both", "short", "long"):
                    sm = m & f[gname] & (np.ones(len(ev), bool) if side == "both" else (ev.side == side).to_numpy())
                    a, b = summary(r[sm & ~test]), summary(r[sm & test])
                    rows.append(dict(strategy=strat, stop_atr=k, gate=gname, side=side,
                                     n_old=a["n"], win_old=a["win"], R_old=a["avgR"],
                                     n_new=b["n"], win_new=b["win"], R_new=b["avgR"],
                                     tot_new=b["totR"], dd_new=b["dd"]))
    res = pd.DataFrame(rows)
    res.to_csv("backtest/reports/no_pattern.csv", index=False)
    print(res[(res.gate != "none") & (res.side == "both")].to_string(index=False))
    print("\n== positive on both periods (gated) ==")
    ok = res[(res.gate != "none") & (res.R_old > 0) & (res.R_new > 0)].sort_values("R_old", ascending=False)
    print(ok.to_string(index=False))


if __name__ == "__main__":
    main()
