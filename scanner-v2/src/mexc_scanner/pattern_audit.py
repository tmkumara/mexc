"""Forward measurement of *frozen* research hypotheses. No trading or win-rate claims."""
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal as D
import json

from .exchange.models import Candle
from .validation_evidence import BAR, expected_open
from .pattern_report import VERSION
from .ai_bridge import ACTION_MAX_AGE

# Do not import the pattern engine here: outcomes must never recalculate the screen.
HORIZON = 6


def event(plan, direction, decision_close, observed_at, future_rows, verified_close):
    """4H level-touch study, NOT a fill simulation. Reject unknowable ordering."""
    if direction not in {'bullish', 'bearish'}:
        raise ValueError('invalid direction')
    side = 1 if direction == 'bullish' else -1
    ref, stop, *targets = [D(x) for x in [plan['reference'], plan['stop'], *plan['targets']]]
    levels = [stop, ref, *targets]
    if (len(targets) != 3 or any(not v.is_finite() or v <= 0 for v in levels)
            or any(side * (b-a) <= 0 for a, b in zip(levels, levels[1:]))):
        raise ValueError('invalid hypothesis')
    if not decision_close <= observed_at < decision_close + BAR:
        raise ValueError('decision window mismatch')
    # Require the entire forward window even when the first bar looks favorable.
    # The bar spanning publication is never a source of credit.
    end = decision_close + (HORIZON + 1) * BAR
    if verified_close < end:
        return 'immature'
    window = []
    for r in future_rows:
        stamp = datetime.fromisoformat(r[0])
        if stamp.utcoffset() is None:
            raise ValueError('missing timezone')
        if decision_close <= stamp < end:
            window.append(Candle(symbol='REPLAY', open_time=stamp.astimezone(timezone.utc),
                                 open=D(r[1]), high=D(r[2]), low=D(r[3]), close=D(r[4]),
                                 volume_contracts=D(0)))
    if [b.open_time for b in window] != [decision_close + i*BAR for i in range(HORIZON + 1)]:
        return 'missing_history'

    def touches(bar, price):
        return bar.low <= price <= bar.high

    def crossed(bar, level, sense):
        return bar.high >= level if sense > 0 else bar.low <= level

    first = window[0]
    if (touches(first, ref) or crossed(first, stop, -side) or crossed(first, targets[0], side)):
        return 'publication_ambiguous'
    active = False
    for b in window[1:]:
        stopped, reached = crossed(b, stop, -side), crossed(b, targets[0], side)
        if not active:
            if (b.open - ref) * side <= 0:
                return 'gap_or_uncertain'
            if not touches(b, ref):
                if reached or stopped:
                    return 'retired_before_retest'
                continue
            if stopped or reached:
                return 'same_bar_ambiguous'
            active = True
        elif stopped and reached:
            return 'same_bar_ambiguous'
        elif stopped:
            return 'stop_first'
        elif reached:
            return 'tp1_first'
    return 'unresolved' if active else 'no_retest'


def stats(counts):
    n = counts['stop_first'] + counts['tp1_first']
    total = sum(counts.values())
    return dict(total=total, outcomes=dict(counts), resolved=n,
                tp1_first_among_resolved=counts['tp1_first']/n if n else None,
                tp1_first_among_all=counts['tp1_first']/total if total else None)


def audit(reports, followup):
    """Fixed observation set. One unambiguous hypothesis per symbol per 4H close."""
    later = datetime.fromisoformat(followup['as_of'])
    delay = followup['publication_delay_seconds']
    if type(delay) is not int or not 0 <= delay <= 300:
        raise ValueError('invalid followup delay')
    cutoff = expected_open(later, delay) + BAR
    population, selected = Counter(), Counter()
    total_screened = total_matched = 0
    seen, collisions = set(), 0
    version = None
    for report in reports:
        if report['shadow_only'] is not True or report['matches'] != len(report['items']):
            raise ValueError('incomplete or non-shadow report')
        if 'offset' in report or 'next_offset' in report:
            raise ValueError('incomplete MCP projection')
        total_screened += report['unique_symbols']
        total_matched += report['matches']
        version = version or report['version']
        if report['version'] != VERSION or report['version'] != version:
            raise ValueError('mixed versions')
        decision_close = datetime.fromisoformat(report['close'])
        if decision_close in seen:
            raise ValueError('duplicate 4H cohort')
        seen.add(decision_close)
        stamp = datetime.fromisoformat(report['published_at'])
        if not datetime.fromisoformat(report['as_of']) <= stamp < later:
            raise ValueError('non-forward comparison')
        captured = datetime.fromisoformat(report['as_of'])
        delay = report['publication_delay_seconds']
        if (type(delay) is not int or not 0 <= delay <= 300
                or (stamp - captured).total_seconds() > ACTION_MAX_AGE
                or decision_close != expected_open(captured, delay) + BAR
                or decision_close != expected_open(stamp, delay) + BAR):
            raise ValueError('invalid frozen decision')
        by_symbol = {}
        for item in report['items']:
            if item['review_only'] and (item['blockers'] or 'hypothesis' not in item
                                        or item['state'] != 'CONFIRMED'):
                raise ValueError('inconsistent frozen decision')
            if 'hypothesis' not in item:
                continue
            by_symbol.setdefault(item['symbol'], []).append(item)
        for symbol, items in by_symbol.items():
            shapes = {(r['direction'], r['hypothesis']['reference'], r['hypothesis']['stop'],
                       tuple(r['hypothesis']['targets'])) for r in items}
            if len(shapes) != 1:
                collisions += 1
                continue
            label = event(items[0]['hypothesis'], items[0]['direction'], decision_close, stamp,
                          followup['dashboard_candles'].get(symbol, []), cutoff)
            population[label] += 1
            if any(r['review_only'] for r in items):
                selected[label] += 1
    if not seen:
        raise ValueError('no frozen decisions')
    return dict(version=version, cohorts=len(seen),
                screened_symbol_closes=total_screened, pattern_rows=total_matched, ambiguous_plans=collisions, horizon_4h=HORIZON,
                before_context_filters=stats(population), after_context_filters=stats(selected),
                comparison='Nested shadow subsets, not historical AI signals, fills, win rate or net PnL.')


if __name__ == '__main__':
    from argparse import ArgumentParser
    from pathlib import Path
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('followup', type=Path)
    parser.add_argument('reports', nargs='+', type=Path)
    args = parser.parse_args()
    reports = (json.loads(p.read_bytes()) for p in args.reports)
    print(json.dumps(audit(reports, json.loads(args.followup.read_bytes())), allow_nan=False))
