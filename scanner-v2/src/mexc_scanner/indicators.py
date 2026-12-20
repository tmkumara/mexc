"""Deterministic confirmed 4H indicator calculations; no trading actions."""
from dataclasses import dataclass
from decimal import Decimal, localcontext
from datetime import timedelta
from mexc_scanner.exchange.reconciliation import expected_open

D = Decimal


def _wilder(values, period):
    if period < 1:
        raise ValueError('Invalid period')
    result = [None] * len(values)
    if len(values) >= period:
        avg = sum(values[:period], D(0)) / period
        result[period-1] = avg
        for i in range(period, len(values)):
            avg = (avg * (period-1) + values[i]) / period
            result[i] = avg
    return tuple(result)


def rsi_series(closes, period=14):
    closes = tuple(closes)
    with localcontext() as ctx:
        ctx.prec = 34
        changes = [b-a for a,b in zip(closes, closes[1:])]
        gains = _wilder([max(x,D(0)) for x in changes], period)
        losses = _wilder([max(-x,D(0)) for x in changes], period)
        return (None,) + tuple(None if g is None else D(50) if g == l == 0 else D(100) if l == 0 else D(100)*g/(g+l) for g,l in zip(gains,losses)) if closes else ()


def atr_series(rows, period=14):
    rows = tuple(rows)
    with localcontext() as ctx:
        ctx.prec = 34
        tr = [max(b.high-b.low, abs(b.high-a.close), abs(b.low-a.close)) for a,b in zip(rows,rows[1:])]
        return (None,) + _wilder(tr,period) if rows else ()


def zone(rsi):
    if not D(0) <= rsi <= D(100):
        raise ValueError('Invalid RSI')
    return 'overbought' if rsi >= 70 else 'strong_bullish' if rsi >= 60 else 'neutral' if rsi > 40 else 'weak_bearish' if rsi > 30 else 'oversold'


@dataclass(frozen=True)
class Indicator:
    symbol: str
    open_time: object
    rsi: Decimal
    previous_rsi: Decimal
    rsi_change_4h: Decimal
    rsi_change_24h: Decimal
    zone: str
    previous_zone: str
    atr: Decimal
    atr_pct: Decimal
    price_change_4h: Decimal
    price_change_24h: Decimal
    relative_volume: Decimal | None


def calculate(rows, clock, delay=30):
    rows = tuple(rows)
    if len(rows) < 200 or clock.utcoffset() is None:
        raise ValueError('Expected 200 confirmed candles and aware clock')
    if any(r.symbol != rows[0].symbol or not r.eligible_for_verification(clock,delay) for r in rows):
        raise ValueError('Mixed symbol or unconfirmed candle')
    if any(b.open_time-a.open_time != timedelta(hours=4) for a,b in zip(rows,rows[1:])) or rows[-1].open_time != expected_open(clock,delay):
        raise ValueError('Noncontinuous or stale history')
    with localcontext() as ctx:
        ctx.prec = 34
        closes = [r.close for r in rows]
        r = rsi_series(closes)
        a = atr_series(rows)[-1]
        volume = sum((x.volume_contracts for x in rows[-21:-1]),D(0))/20
        pct = lambda old: (closes[-1]/old-1)*100
        return Indicator(rows[-1].symbol,rows[-1].open_time,r[-1],r[-2],r[-1]-r[-2],r[-1]-r[-7],zone(r[-1]),zone(r[-2]),a,a/closes[-1]*100,pct(closes[-2]),pct(closes[-7]),rows[-1].volume_contracts/volume if volume else None)


def heatmap_point(indicator, decision):
    if indicator.symbol != decision.symbol:
        raise ValueError('Symbol mismatch')
    if not decision.full or decision.oi is None:
        return None
    oi = D(decision.oi)
    if not oi.is_finite() or oi <= 0:
        return None
    return dict(symbol=indicator.symbol, open_time=indicator.open_time.isoformat(), rsi=str(indicator.rsi), oi_usdt=str(oi), price_change_24h=str(indicator.price_change_24h), liquid=decision.liquid, zone=indicator.zone)


def breadth(indicators):
    items = tuple(indicators)
    if len({i.symbol for i in items}) != len(items) or len({i.open_time for i in items}) > 1:
        raise ValueError('Duplicate or mixed-time breadth')
    return {z:sum(i.zone == z for i in items) for z in ('overbought','strong_bullish','neutral','weak_bearish','oversold')}
