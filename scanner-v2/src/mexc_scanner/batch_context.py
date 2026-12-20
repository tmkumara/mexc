"""Bounded read-only AI projections from one immutable snapshot."""
from . import ai_bridge as bridge


def overview(directory):
    s, meta = bridge.read_snapshot(directory)
    return dict(meta, coverage=s.get('coverage'), market_regime=s.get('market_regime'), ranked=s.get('ranked', []), research_alerts=s.get('research_alerts', []), ai_eligible=s.get('ai_eligible', []), timeframes=s.get('timeframes', {}), limitations=s.get('limitations', []), monthly_research=s.get('monthly_research', {}), ledger_counts=s.get('ledger_counts', {}))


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
        rows = s['dashboard_candles'][symbol]
        result[symbol] = dict(candles=rows[-60:], history_count=len(rows), history_high=max((float(r[2]) for r in rows), default=None), history_low=min((float(r[3]) for r in rows), default=None), indicator=s['dashboard_indicators'][symbol], patterns=s.get('geometric_patterns', {}).get(symbol, []), timeframes=s.get('timeframes', {}).get(symbol, {}), contract=s.get('contract_risk', {}).get(symbol, {}), liquidation_verified=False)
    return dict(meta, symbols=result, candle_columns=['open_time','open','high','low','close'], limitations=['Last 60 completed 4H candles per symbol; 1H/1D summaries only', 'Live mark price, maintenance tiers and collateral not verified'])
