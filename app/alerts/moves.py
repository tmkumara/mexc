"""Strong-move detector: a closed candle with a big body and a volume spike."""

from __future__ import annotations

import numpy as np
import pandas as pd

from app.indicators import atr as atr_fn

BODY_ATR = 2.5     # body at least 2.5 x ATR (ATR measured before this candle)
VOLUME_X = 3.0     # volume at least 3 x the previous 20-candle average
LOOKBACK = 20


def strong_move(df: pd.DataFrame) -> dict | None:
    """Check the last closed candle of `df`. Returns move details or None."""
    if len(df) < LOOKBACK + 16:
        return None
    a = np.asarray(atr_fn(df, 14), float)
    o, c, v = (df[k].to_numpy(float) for k in ("open", "close", "volume"))
    atr_prev = a[-2]
    avg_vol = v[-LOOKBACK - 1:-1].mean()
    if not atr_prev > 0 or not avg_vol > 0:
        return None
    body = c[-1] - o[-1]
    body_atr = abs(body) / atr_prev
    vol_x = v[-1] / avg_vol
    if body_atr < BODY_ATR or vol_x < VOLUME_X:
        return None
    return {
        "direction": "up" if body > 0 else "down",
        "change_pct": round(100 * body / o[-1], 2),
        "body_atr": round(float(body_atr), 2),
        "volume_x": round(float(vol_x), 2),
        "close": float(c[-1]),
        "candle_time": int(df.index[-1]),
    }
