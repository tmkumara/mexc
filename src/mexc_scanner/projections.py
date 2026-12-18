"""Hypothetical ATR scenarios, never executable orders."""
from decimal import Decimal as D
import hashlib

def project(ranked, close, atr):
    if ranked['score']<65: return None
    if not close.is_finite() or not atr.is_finite() or close<=0 or atr<=0: raise ValueError('Invalid price or ATR')
    if ranked['direction'] not in ('bullish','bearish'): raise ValueError('Invalid direction')
    sign=1 if ranked['direction']=='bullish' else -1
    stop=close-sign*atr*D('1.5'); target=close+sign*atr*3
    if min(stop,target)<=0: return None
    key='|'.join(str(ranked[k]) for k in ('symbol','time','direction'))
    return dict(id=hashlib.sha256(key.encode()).hexdigest(),symbol=ranked['symbol'],time=ranked['time'],direction=ranked['direction'],entry=close,invalidation=stop,target=target,rr=D(2),mode='research_only')
