"""Transparent bounded research score; correlated patterns count once."""
from decimal import Decimal as D

def rank(indicator, decision, structure, patterns, btc):
    if indicator.symbol!=structure['symbol'] or indicator.open_time!=structure['open_time'] or indicator.open_time!=btc.open_time:
        raise ValueError('Snapshot mismatch')
    if not decision.liquid or indicator.symbol=='BTC_USDT': return None
    direction=structure['trend']
    if direction not in ('bullish','bearish'): return None
    sign=1 if direction=='bullish' else -1
    components=dict(structure=25,momentum=20 if sign*(indicator.rsi-50)>0 else 0,relative=20 if sign*(indicator.price_change_24h-btc.price_change_24h)>0 else 0,pattern=20 if any(p['direction']==direction for p in patterns) else 0,volume=15 if indicator.relative_volume>=D('1.2') else 0)
    return dict(symbol=indicator.symbol,time=indicator.open_time,direction=direction,score=sum(components.values()),components=components)
