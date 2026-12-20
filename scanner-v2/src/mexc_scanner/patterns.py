"""Causal research pattern observations, not validated trading signals."""
from decimal import Decimal as D

def detect(rows, st):
    if len(rows)<20 or st['open_time']!=rows[-1].open_time or st['symbol']!=rows[-1].symbol:
        raise ValueError('Invalid pattern input')
    a,b=rows[-2:]; out=[]
    def add(name, direction, condition):
        if condition: out.append(dict(symbol=b.symbol,time=b.open_time,pattern=name,direction=direction))
    body=abs(b.close-b.open); span=b.high-b.low
    upper=b.high-max(b.open,b.close); lower=min(b.open,b.close)-b.low
    add('bullish_engulfing','bullish',a.close<a.open and b.close>b.open and b.open<=a.close and b.close>=a.open)
    add('bearish_engulfing','bearish',a.close>a.open and b.close<b.open and b.open>=a.close and b.close<=a.open)
    add('hammer','bullish',body>0 and lower>=2*body and upper<=body)
    add('shooting_star','bearish',body>0 and upper>=2*body and lower<=body)
    add('doji','neutral',span>0 and body<=span*D('.1'))
    add('inside_bar','neutral',b.high<a.high and b.low>a.low)
    add('outside_bar','neutral',b.high>a.high and b.low<a.low)
    add('range_break_up','bullish',b.close>max(r.high for r in rows[-20:-1]))
    add('range_break_down','bearish',b.close<min(r.low for r in rows[-20:-1]))
    for kind in ('BOS','CHoCH'):
        for direction in ('bullish','bearish'):
            add(kind.lower()+'_'+direction,direction,any(e['kind']==kind and e['direction']==direction and e['time']==b.open_time for e in st['events']))
    from .chart_geometry import geometry
    return out+geometry(rows,st)
