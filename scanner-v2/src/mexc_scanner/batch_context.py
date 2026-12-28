"""Bounded read-only AI projections from one immutable snapshot."""
from . import ai_bridge as bridge
from datetime import datetime, timezone

from .validation_evidence import BAR, expected_open, focused


def overview(directory, *, compact=False):
    s, meta = bridge.read_snapshot(directory)
    ranked = s.get('ranked', [])
    alerts = s.get('research_alerts', [])
    benchmark_names = ('BTC_USDT', 'ETH_USDT')
    benchmarks = {name: s.get('benchmarks', {}).get(name) for name in benchmark_names}
    delay = s.get('publication_delay_seconds', 30)
    expected = expected_open(datetime.now(timezone.utc), delay) + BAR
    latest = {}
    for name, benchmark in benchmarks.items():
        opening = (benchmark or {}).get('open_time')
        try:
            parsed = datetime.fromisoformat(opening)
            latest[name] = parsed + BAR if parsed.utcoffset() is not None else None
        except (ValueError, TypeError):
            latest[name] = None
    benchmark_close = latest['BTC_USDT']
    result = dict(
        meta, coverage=s.get('coverage'), market_regime=s.get('market_regime'),
        ranked=ranked, research_alerts=alerts, ai_eligible=s.get('ai_eligible', []),
        benchmarks=benchmarks, candidate_count=len(ranked), alert_count=len(alerts),
        unique_symbol_count=len({row['symbol'] for row in ranked + alerts if 'symbol' in row}),
        latest_close=benchmark_close.isoformat() if benchmark_close else None,
        expected_close=expected.isoformat(),
        latest_close_consistent=benchmark_close == expected and all(
            close == expected for close in latest.values() if close is not None),
        limitations=s.get('limitations', []),
    )
    frames = s.get('timeframes', {})
    if compact:
        result.update(contract_version='2.3',
                      timeframes={name: frames.get(name) for name in benchmark_names})
    else:
        result.update(timeframes=frames, monthly_research=s.get('monthly_research', {}),
                      ledger_counts=s.get('ledger_counts', {}))
    return result


def batch(directory, symbols, expected_snapshot):
    s, meta = bridge.read_snapshot(directory)
    if meta['snapshot'] != expected_snapshot:
        raise ValueError('snapshot mismatch')
    if not 1 <= len(symbols) <= 6 or len(set(symbols)) != len(symbols):
        raise ValueError('one to six unique symbols required')
    result = {}
    for symbol in symbols:
        if symbol not in s.get('ai_eligible', []):
            raise ValueError('symbol not eligible')
        rows = s.get('dashboard_candles', {}).get(symbol, [])
        evidence = focused(s, symbol)
        prices_valid = 'INVALID_CANDLE' not in evidence['blockers']
        result[symbol] = dict(candles=rows[-60:], evidence=evidence, history_count=len(rows), history_high=max((float(r[2]) for r in rows), default=None) if prices_valid else None, history_low=min((float(r[3]) for r in rows), default=None) if prices_valid else None, indicator=s.get('dashboard_indicators', {}).get(symbol), patterns=s.get('geometric_patterns', {}).get(symbol, []), timeframes=s.get('timeframes', {}).get(symbol, {}), contract=s.get('contract_risk', {}).get(symbol, {}), liquidation_verified=False)
    return dict(meta, symbols=result, candle_columns=['open_time','open','high','low','close'], limitations=['Last 60 completed 4H candles per symbol; 1H/1D summaries only', 'Live mark price, maintenance tiers and collateral not verified'])
