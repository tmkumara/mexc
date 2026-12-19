"""Synthetic candle series drawn through waypoints, for pattern tests."""

import numpy as np
import pandas as pd

H4 = 4 * 3600


def path(points: list[tuple[int, float]], wiggle: float = 0.15, seed: int = 1) -> pd.DataFrame:
    """Closes follow straight segments between (bar, price) points; each candle
    spans +-0.6 around its close, so ATR is about 1.2 and the waypoints are the
    clear swing highs / lows."""
    xs, ys = zip(*points)
    bars = np.arange(xs[0], xs[-1] + 1)
    close = np.interp(bars, xs, ys)
    rng = np.random.default_rng(seed)
    close = close + rng.uniform(-wiggle, wiggle, len(close))
    close[np.isin(bars, xs)] = np.array(ys)  # exact at the waypoints
    open_ = np.concatenate([[close[0]], close[:-1]])
    pts = dict(points)
    high = np.maximum(open_, close) + 0.6
    low = np.minimum(open_, close) - 0.6
    for b, p in pts.items():  # make waypoints the extreme of their window
        i = b - xs[0]
        is_top = (i > 0 and close[i] >= close[i - 1]) or (i == 0)
        if is_top:
            high[i] = p + 1.0
        else:
            low[i] = p - 1.0
    vol = np.full(len(close), 1000.0)
    return pd.DataFrame(
        {"open": open_, "high": high, "low": low, "close": close, "volume": vol},
        index=pd.Index([1_700_006_400 + int(b) * H4 for b in bars], name="open_time"),
    )
