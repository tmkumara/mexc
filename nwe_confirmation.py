"""Closed-bar swing direction and two-candle confirmation for public NWE alerts."""

import numpy as np


def _swings(values, high):
    ranked = values if high else -values
    return [values[i] for i in range(2, len(values)-2)
            if ranked[i] == max(ranked[i-2:i+3]) and (ranked[i-2:i+3] == ranked[i]).sum() == 1]


def swing_direction(hourly):
    bars = hourly.tail(24)
    highs = _swings(bars.high.to_numpy(), True)
    lows = _swings(bars.low.to_numpy(), False)
    if len(highs) < 2 or len(lows) < 2:
        return 0
    higher = int(np.sign(highs[-1]-highs[-2]))
    lower = int(np.sign(lows[-1]-lows[-2]))
    return higher if higher == lower else 0


def range_break(quarter, stamp, step, side, origin, max_bars):
    breached = False
    for number in range(1, max_bars+1):
        at = stamp+(number-1)*step
        candle, previous = quarter.loc[at], quarter.loc[at-step]
        breached |= candle.low < origin.low if side == 1 else candle.high > origin.high
        if number > 1 and breached:
            return None
        level = previous.high if side == 1 else previous.low
        if side*(candle.close-level) > 0:
            return number
    return None
