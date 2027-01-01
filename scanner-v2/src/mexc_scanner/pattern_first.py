"""Pattern-first shadow screen. Evidence only. The code-review adapter owns proposals."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal as D, ROUND_CEILING, ROUND_FLOOR

from .exchange.models import Candle
from .exchange.reconciliation import expected_open
from .indicators import calculate
from .main_patterns.adapter import geometric
from .market_structure import structure
from .pattern_report import VERSION
from .patterns import detect
from .universe import Policy
from .validation_evidence import BAR, check_tick, focused

BENCHMARKS = ('BTC_USDT', 'ETH_USDT')
NAMES = {
    'bullish': {'double_bottom', 'inverse_head_shoulders', 'falling_wedge',
                'bullish_rectangle', 'bullish_pennant', 'range_break_up'},
    'bearish': {'double_top', 'head_shoulders', 'rising_wedge',
                'bearish_rectangle', 'bearish_pennant', 'range_break_down'},
}
ALIASES = {'head_and_shoulders': 'head_shoulders',
           'inverse_head_and_shoulders': 'inverse_head_shoulders'}
TAGS = set.union(*NAMES.values())
TRENDS = {'bullish', 'bearish', 'mixed'}
INPUT_ERRORS = (ValueError, KeyError, TypeError, ArithmeticError, IndexError, AttributeError)


def unverified(matches, reason):
    return [dict(pattern=name, direction=side, state='UNVERIFIED', blockers=[reason])
            for name, side in sorted(matches)]


def candidates(snapshot):
    """Union of both original sources; do not discard opposing alerts or trust score."""
    seen = defaultdict(set)
    for group in ('ranked', 'research_alerts'):
        rows = snapshot[group]
        if not isinstance(rows, list):
            raise ValueError('missing screen')
        for row in rows:
            tags = row['patterns'] if group == 'ranked' else [row.get('pattern')]
            if not isinstance(tags, list):
                raise ValueError('invalid patterns')
            for tag in tags:
                name = ALIASES.get(tag, tag)
                if name in TAGS:
                    symbol, direction = row['symbol'], row['direction']
                    if not isinstance(symbol, str) or not symbol or not isinstance(direction, str):
                        raise ValueError('invalid candidate identity')
                    seen[symbol].add((name, direction))
    return seen


def history(s, symbol, clock, delay):
    evidence = focused(s, symbol)
    if evidence['blockers']:
        raise ValueError(','.join(evidence['blockers']))
    if evidence['volume_units'] != 'contracts':
        raise ValueError('VOLUME_UNVERIFIED')
    bars = [
        Candle(symbol=symbol, open_time=datetime.fromisoformat(r[0]).astimezone(timezone.utc),
               open=D(r[1]), high=D(r[2]), low=D(r[3]), close=D(r[4]), volume_contracts=D(v))
        for r, v in zip(s['dashboard_candles'][symbol], s['validation_volume_contracts'][symbol],
                        strict=True)
    ]
    if any(b.volume_contracts < 0 for b in bars) or bars[-1].volume_contracts <= 0:
        raise ValueError('VOLUME_UNVERIFIED')
    indicator = calculate(bars, clock, delay)
    if (indicator.atr <= 0 or indicator.relative_volume is None
            or not 0 <= indicator.rsi <= 100):
        raise ValueError('INDICATORS_UNAVAILABLE')
    return bars, indicator, structure(bars, clock, delay), evidence


def context(s, symbol, clock, delay):
    frames = s['timeframes'][symbol]
    trends = {}
    for name, seconds in [('1H', 3600), ('1D', 86400)]:
        frame = frames[name]
        opening = datetime.fromisoformat(frame['open_time'])
        expected = int(clock.timestamp() - delay) // seconds * seconds - seconds
        metrics = [number(frame[k]) for k in ('close', 'ema50', 'ema200')]
        if (min(metrics) <= 0 or opening.utcoffset() is None or opening.timestamp() != expected
                or frame['count'] < 200 or frame['trend'] not in TRENDS
                or symbol + '/' + name in s.get('timeframe_errors', {})):
            raise ValueError('TIMEFRAME_' + name)
        price, fast, slow = metrics
        inferred = ('bullish' if price > fast > slow else
                    'bearish' if price < fast < slow else 'mixed')
        if frame['trend'] != inferred:
            raise ValueError('INCONSISTENT_TIMEFRAME_' + name)
        trends[name] = frame['trend']
    return trends


def number(value):
    x = D(str(value))
    if not x.is_finite() or x.adjusted() not in range(-18, 21):
        raise ValueError('invalid number')
    return x


def contract(s, symbol, clock):
    policy = Policy()
    c = s['contract_risk'][symbol]
    tick = number(c['priceUnit'])
    if c['symbol'] != symbol or tick <= 0:
        raise ValueError('CONTRACT_OR_TICK')
    if not 0 <= int(clock.timestamp() * 1000) - c['ticker_at_ms'] <= policy.age_seconds * 1000:
        raise ValueError('TICKER_TIME')
    if (number(c['estimated_oi_usdt']) < policy.oi
            or number(c['turnover_24h_usdt']) < policy.turnover
            or not 0 <= number(c['spread_pct']) <= policy.spread_pct):
        raise ValueError('LIQUIDITY')
    return tick


def geometry(rows, observed, matches):
    """Re-run scanner rules on this exact prefix. Never trust a label or a wick."""
    wanted = {(name, side) for name, side in matches if name in NAMES.get(side, set())}
    levels = defaultdict(set)
    for p in detect(rows, observed):
        side, key = p['direction'], ALIASES.get(p['pattern'], p['pattern'])
        if (key, side) not in wanted:
            continue
        up = side == 'bullish'
        if key.startswith('range_break_'):
            previous = rows[-20:-1]  # same exclusion of current candle as patterns.detect
            boundary = max(b.high for b in previous) if up else min(b.low for b in previous)
        else:
            # For a wedge/rectangle/pennant the second line is the lower boundary.
            lines = p['lines']
            boundary = number(lines[0 if up or len(lines) == 1 else 1][-1]['price'])
        levels[key, side].add(('CONFIRMED', boundary))
    if any(not key.startswith('range_break_') for key, _ in wanted):
        for p in geometric(rows):
            name, side = ALIASES.get(p['pattern'], p['pattern']), p['direction']
            if (name, side) in wanted:
                state = 'CONFIRMED' if p['status'] == 'broken_out' else 'FORMING'
                levels[name, side].add((state, number(p['trigger'])))
    return levels


def structural_levels(rows, swings, direction, boundary, tick):
    """Hypothetical retest, not a market quote or a 15M fill. Never pad missing TPs."""
    up = direction == 'bullish'
    sign = 1 if up else -1
    favorable, adverse = ('high', 'low') if up else ('low', 'high')
    entry = (boundary / tick).to_integral_value(rounding=ROUND_CEILING if up else ROUND_FLOOR) * tick
    if entry <= 0 or sign * (rows[-1].close - entry) <= 0:
        raise ValueError('CLOSE_NOT_BEYOND_TICK')
    # Reference levels must be known before the breakout candle opens.
    prior = [p for p in swings if p['confirmed_at'] < rows[-1].open_time]
    anchor = next((p for p in reversed(prior) if p['side'] == adverse), None)
    if anchor is None or sign * (entry - anchor['price']) <= 0:
        raise ValueError('NO_INVALIDATION')
    stop = anchor['price'] - sign * tick
    if stop <= 0 or (rows[-1].low <= stop if up else rows[-1].high >= stop):
        raise ValueError('INVALIDATION_TOUCHED')
    # Nearest first, collapse repeated levels. Never step over a close obstacle
    # just to make the apparent R multiple larger.
    levels = sorted({p['price'] for p in prior if p['side'] == favorable
                     and sign * (p['price'] - entry) > 0}, reverse=not up)
    if len(levels) < 3:
        raise ValueError('FEWER_THAN_THREE_PIVOTS')
    targets = [level - sign * tick for level in levels[:3]]
    if min(targets) <= 0 or sign * (targets[0] - entry) <= 0:
        raise ValueError('OBSTACLE_AT_ENTRY')
    touched = rows[-1].high >= targets[0] if up else rows[-1].low <= targets[0]
    if touched:
        raise ValueError('FIRST_TARGET_ALREADY_TOUCHED')
    risk = abs(entry - stop)
    return dict(reference=str(entry), stop=str(stop), targets=list(map(str, targets)),
                invalidation_pivot=anchor['pivot_time'].isoformat(),
                gross_r=[str(round(abs(t - entry) / risk, 4)) for t in targets],
                risk_pct=str(round(risk * 100 / entry, 4)))


def assess(s, symbol, matches, clock, delay, benchmarks):
    result = []
    if symbol not in s['ai_eligible']:
        return unverified(matches, 'NOT_ELIGIBLE')
    try:
        rows, indicator, observed, evidence = history(s, symbol, clock, delay)
    except INPUT_ERRORS as exc:
        reason = 'CANDLE_EVIDENCE'
        if isinstance(exc, ValueError) and str(exc) in ('VOLUME_UNVERIFIED', 'INDICATORS_UNAVAILABLE'):
            reason = str(exc)
        return unverified(matches, reason)
    errors = []
    try:
        tick = contract(s, symbol, clock)
        if not check_tick(s, symbol, (p for b in rows for p in (b.open, b.high, b.low, b.close))):
            raise ValueError
    except INPUT_ERRORS:
        errors.append('LIQUIDITY_OR_TICK')
    try:
        frames = context(s, symbol, clock, delay)
    except INPUT_ERRORS:
        frames = {}
        errors.append('TIMEFRAMES')
    if symbol in s.get('geometric_errors', {}):
        errors.append('GEOMETRY_ERROR')
    try:
        levels = geometry(rows, observed, matches)
    except INPUT_ERRORS:
        levels = {}
        errors.append('DETECTOR_ERROR')
    if len({side for _, side in matches}) > 1:
        errors.append('OPPOSING_PATTERN')
    for name, side in sorted(matches):
        blockers = errors.copy()
        record = dict(pattern=name, direction=side, state='UNVERIFIED', blockers=blockers)
        result.append(record)
        values = levels.get((name, side), ())
        if len(values) != 1:
            blockers.append('AMBIGUOUS_GEOMETRY' if values else 'NOT_REPRODUCED')
            continue
        state, boundary = next(iter(values))
        record.update(state=state, boundary=str(boundary))
        if boundary <= 0:
            blockers.append('NON_POSITIVE_BOUNDARY')
            continue
        if state == 'FORMING':
            blockers.append('AWAITING_CLOSE')
        opposition = 'bullish' if side == 'bearish' else 'bearish'
        if observed['trend'] != side:
            blockers.append('STRUCTURE_NOT_ALIGNED')
        for label, trend in frames.items():
            if trend == opposition:
                blockers.append(label + '_OPPOSES')
        for benchmark, chart in benchmarks.items():
            if opposition in chart.values():
                blockers.append(benchmark + '_OPPOSES')
        if s.get('market_regime', {}).get('regime') == opposition:
            blockers.append('REGIME_OPPOSES')
        if not errors and state == 'CONFIRMED':
            try:
                plan = structural_levels(rows, observed['swings'], side, boundary, tick)
                if not check_tick(s, symbol, [plan['reference'], plan['stop'], *plan['targets']]):
                    raise ValueError('UNVERIFIED_TICK')
                record['hypothesis'] = plan
                if abs(D(plan['stop']) - D(plan['reference'])) * 100 >= 5 * D(plan['reference']):
                    blockers.append('STOP_DISTANCE_AT_LEAST_5_PCT')
                # Experimental bottleneck to measure, never a change to live gates.
                if abs(D(plan['targets'][0]) - D(plan['reference'])) < abs(D(plan['stop']) - D(plan['reference'])):
                    blockers.append('NEAR_OBSTACLE_BEFORE_1R')
            except ValueError as exc:
                blockers.append(str(exc))
        record.update(trend=observed['trend'], frames=frames,
                      rsi=str(round(indicator.rsi, 2)), atr=str(indicator.atr),
                      relative_volume=str(round(indicator.relative_volume, 3)),
                      divergence=[p['kind'] for p in evidence['divergences'][-2:]])
    return result


def screen(s):
    clock = datetime.fromisoformat(s['as_of'])
    delay = s['publication_delay_seconds']
    if type(delay) is not int or not 0 <= delay <= 300:
        raise ValueError('invalid publication delay')
    close = expected_open(clock, delay) + BAR
    universe = candidates(s)
    regime = s['market_regime']['regime']
    blockers = []
    if not isinstance(s['ai_eligible'], list):
        raise ValueError('missing eligibility set')
    if regime not in TRENDS:
        blockers.append('UNKNOWN_REGIME')
    if not isinstance(s['coverage']['errors'], dict):
        raise ValueError('missing scan error map')
    if s['coverage']['errors']:
        blockers.append('SCAN_ERRORS')
    benchmarks = {}
    for symbol in BENCHMARKS:
        try:
            if symbol not in s['ai_eligible']:
                raise ValueError('benchmark not eligible')
            _, _, observed, _ = history(s, symbol, clock, delay)
            benchmarks[symbol] = {'4H': observed['trend'], **context(s, symbol, clock, delay)}
            if observed['trend'] not in TRENDS:
                blockers.append(symbol + '_STRUCTURE')
        except INPUT_ERRORS:
            blockers.append(symbol + '_INCOMPLETE')
    items = []
    for symbol, matches in sorted(universe.items()):
        try:
            reports = assess(s, symbol, matches, clock, delay, benchmarks)
        except INPUT_ERRORS:
            reports = unverified(matches, 'DATA_ERROR')
        items.extend(dict(symbol=symbol, **record) for record in reports)
    shapes = defaultdict(set)
    for row in items:
        if 'hypothesis' in row:
            h = row['hypothesis']
            shapes[row['symbol']].add((row['direction'], h['reference'], h['stop'], tuple(h['targets'])))
    for row in items:
        if len(shapes[row['symbol']]) > 1:
            row['blockers'].append('AMBIGUOUS_PLAN')
        row['blockers'].extend(blockers)
        row['review_only'] = not row['blockers'] and 'hypothesis' in row
        row['watch_only'] = row['blockers'] == ['AWAITING_CLOSE']
    items.sort(key=lambda r: (not r['review_only'], not r['watch_only'], r['state'] != 'CONFIRMED',
                              len(r['blockers']), r['symbol'], r['pattern'], r['direction']))
    return dict(version=VERSION, shadow_only=True, liquidation_verified=False,
                funding_verified=False, trade_eligible=False, as_of=s['as_of'], close=close.isoformat(),
                benchmarks=benchmarks, regime=regime, global_blockers=blockers,
                unique_symbols=len(universe), matches=len(items),
                watch_symbols=len({r['symbol'] for r in items if r['watch_only']}),
                review_symbols=len({r['symbol'] for r in items if r['review_only']}),
                blockers=dict(Counter(b for r in items for b in r['blockers'])), items=items,
                limitations=['Shadow evidence only; no automatic submission or order.',
                             'Hypothetical 4H retest; costs, liquidation and fills not verified.'])
