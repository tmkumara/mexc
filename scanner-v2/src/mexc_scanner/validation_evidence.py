"""Snapshot-bound evidence derived from the scanner's completed candles."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from dataclasses import dataclass

from .exchange.reconciliation import expected_open
from .indicators import atr_series, rsi_series
from .market_structure import structure

BAR = timedelta(hours=4)


@dataclass(frozen=True)
class EvidenceBar:
    symbol: str
    open_time: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal

    def eligible_for_verification(self, clock, delay):
        return self.open_time + BAR + timedelta(seconds=delay) <= clock


def focused(snapshot, symbol, *, pivot_left=2, pivot_right=2):
    clock = datetime.fromisoformat(snapshot['as_of'])
    delay = snapshot.get('publication_delay_seconds', 30)
    rows = snapshot.get('dashboard_candles', {}).get(symbol, [])
    volumes = snapshot.get('validation_volume_contracts', {}).get(symbol)
    expected = expected_open(clock, delay) + BAR
    blockers = set()
    bars = []
    seen = set()
    for row in rows:
        try:
            opening = datetime.fromisoformat(row[0])
            if opening.utcoffset() is None:
                raise ValueError
            opening = opening.astimezone(timezone.utc)
            o, h, l, c = map(Decimal, row[1:5])
            if not all(p.is_finite() and p > 0 for p in (o, h, l, c)):
                raise ValueError
            if h < max(o, c, l) or l > min(o, c):
                raise ValueError
        except (ValueError, TypeError, IndexError, InvalidOperation):
            blockers.add('INVALID_CANDLE')
            continue
        if opening.hour % 4 or opening.minute or opening.second or opening.microsecond:
            blockers.add('INVALID_4H_BOUNDARY')
        if opening in seen:
            blockers.add('DUPLICATE_CANDLE')
        seen.add(opening)
        if bars and opening - bars[-1].open_time != BAR:
            blockers.add('CANDLE_ORDER_OR_GAP')
        if opening > clock:
            blockers.add('FUTURE_CANDLE')
        if opening + BAR > clock - timedelta(seconds=delay):
            blockers.add('INCOMPLETE_CANDLE')
        bars.append(EvidenceBar(symbol, opening, o, h, l, c))
    latest = bars[-1].open_time + BAR if bars else None
    if latest != expected:
        blockers.add('LATEST_CANDLE_MISSING')
    if len(bars) < 200:
        blockers.add('INSUFFICIENT_HISTORY')
    result = dict(blockers=sorted(blockers), latest_close=latest.isoformat() if latest else None,
                  expected_close=expected.isoformat(), volume_units=None, volume_source=None,
                  data=None, structure=None, divergences=None,
                  columns=['close_time', 'rsi14', 'atr14', 'volume'])
    if blockers:
        return result
    if len(volumes or []) == len(bars):
        try:
            values = [Decimal(value) for value in volumes]
            if all(value.is_finite() and value >= 0 for value in values):
                result.update(volume_units='contracts', volume_source='snapshot MEXC 4H candles')
        except (InvalidOperation, TypeError, ValueError):
            pass
    if result['volume_units'] is None:
        volumes = [None] * len(bars)
    rsi = rsi_series(bar.close for bar in bars)
    atr = atr_series(bars)
    result['data'] = [
        [(bar.open_time + BAR).isoformat(), str(r), str(a), volume]
        for bar, r, a, volume in list(zip(bars, rsi, atr, volumes))[-60:]
    ]
    observed = structure(bars, clock, delay, left=pivot_left, right=pivot_right)
    candles_by_time = {bar.open_time: bar for bar in bars}
    by_time = {bar.open_time: value for bar, value in zip(bars, rsi)}
    pivots = {}
    divergence = []
    swings = []
    for pivot in observed['swings']:
        value = by_time[pivot['pivot_time']]
        pivot_bar = candles_by_time[pivot['pivot_time']]
        body = (pivot_bar.open, pivot_bar.close)
        zone = (max(body), pivot_bar.high) if pivot['side'] == 'high' else (pivot_bar.low, min(body))
        point = dict(side=pivot['side'], price=str(pivot['price']), label=pivot['label'],
                     wick_zone=list(map(str, zone)),
                     pivot_time=pivot['pivot_time'].isoformat(),
                     confirmed_at=(pivot['confirmed_at'] + BAR).isoformat(),
                     rsi14=str(value) if value is not None else None)
        swings.append(point)
        previous = pivots.get(pivot['side'])
        if previous and value is not None and previous['rsi14'] is not None:
            price_delta = pivot['price'] - Decimal(previous['price'])
            rsi_delta = value - Decimal(previous['rsi14'])
            if price_delta * rsi_delta < 0:
                bullish = pivot['side'] == 'low'
                regular = (price_delta < 0) == bullish
                divergence.append(dict(kind=('regular_' if regular else 'hidden_') +
                                       ('bullish' if bullish else 'bearish'),
                                       pivots=[previous, point], invalidation_level=point['price']))
        pivots[pivot['side']] = point
    current = bars[-1]
    current_atr = atr[-1]
    for side, point in pivots.items():
        level = Decimal(point['price'])
        point['distance_atr'] = str(abs(current.close - level) / current_atr) if current_atr else None
        point['role'] = 'resistance_reference' if side == 'high' else 'support_reference'
    range_bounds = None
    if 'low' in pivots and 'high' in pivots:
        lower, upper = Decimal(pivots['low']['price']), Decimal(pivots['high']['price'])
        if lower < upper:
            range_bounds = dict(low=str(lower), high=str(upper), close_inside=lower <= current.close <= upper)
    rejections = []
    for side, point in pivots.items():
        lower, upper = map(Decimal, point['wick_zone'])
        if side == 'high' and current.high >= lower and current.close < lower:
            rejections.append(dict(side=side, wick_zone=point['wick_zone'], close_time=latest.isoformat()))
        if side == 'low' and current.low <= upper and current.close > upper:
            rejections.append(dict(side=side, wick_zone=point['wick_zone'], close_time=latest.isoformat()))
    last_break = next((event for event in reversed(observed['events'])
                       if event['kind'] in {'initial_break', 'BOS', 'CHoCH'}), None)
    retest = None
    if last_break and last_break['time'] < current.open_time:
        level = last_break['level']
        bullish = last_break['direction'] == 'bullish'
        if current.low <= level <= current.high:
            held = current.close > level if bullish else current.close < level
            retest = dict(level=str(level), direction=last_break['direction'],
                          observation='close_held_level' if held else 'close_failed_to_hold_level',
                          close_time=latest.isoformat())
    result['structure'] = dict(
        trend=observed['trend'], pivot_left=pivot_left, pivot_right=pivot_right, swings=swings[-20:],
        levels=pivots, latest_break_retest=retest, latest_rejections=rejections,
        swing_range=range_bounds,
        close_change_atr=str((current.close - bars[-2].close) / current_atr) if current_atr else None,
        wick_probe_limitation='Wick probes describe OHLC behavior only. Order-book liquidity is unavailable.',
        events=[
            dict(kind=event['kind'], direction=event['direction'], level=str(event['level']),
                 close_time=(event['time'] + BAR).isoformat(), pivot_time=event['pivot_time'].isoformat())
            for event in observed['events'][-10:]
        ])
    result['divergences'] = divergence[-8:]
    return result


def require_action_evidence(snapshot, symbol, now):
    # V2.2 snapshots use their existing write contract until V2.3 publishes.
    if 'publication_delay_seconds' not in snapshot:
        return None
    evidence = focused(snapshot, symbol)
    expected = expected_open(now, snapshot['publication_delay_seconds']) + BAR
    if evidence['latest_close'] != expected.isoformat():
        raise ValueError('latest candle missing')
    if evidence['blockers']:
        if evidence['blockers'] == ['INSUFFICIENT_HISTORY']:
            raise ValueError('insufficient history')
        raise ValueError('candle continuity error')
    return evidence


def check_tick(snapshot, symbol, prices):
    tick_raw = snapshot.get('contract_risk', {}).get(symbol, {}).get('priceUnit')
    if tick_raw is None:
        return False
    try:
        tick = Decimal(str(tick_raw))
    except InvalidOperation:
        return False
    if not tick.is_finite() or tick <= 0:
        return False
    numerator, denominator = tick.as_integer_ratio()
    for price in prices:
        top, bottom = Decimal(price).as_integer_ratio()
        if (top * denominator) % (bottom * numerator):
            raise ValueError('invalid tick alignment')
    return True


def plan_diagnostics(evidence, direction, entry, stop, targets):
    if evidence is None:
        return None
    risk = abs(entry - stop)
    atr = Decimal(evidence['data'][-1][2])
    levels = evidence['structure']['levels']
    bullish = direction == 'bullish'
    reference = levels.get('low' if bullish else 'high')
    obstacle = levels.get('high' if bullish else 'low')
    if obstacle:
        level = Decimal(obstacle['price'])
        if not min(entry, targets[-1]) < level < max(entry, targets[-1]):
            obstacle = None
    return dict(risk_atr=str(risk / atr) if atr else None,
                invalidation_reference=reference, potential_target_obstacle=obstacle)
