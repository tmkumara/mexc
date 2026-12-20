"""Causal research replay; no historical liquidity or execution assumptions."""
from decimal import Decimal as D
from datetime import timedelta
from types import SimpleNamespace
from .indicators import calculate
from .market_structure import structure
from .patterns import detect
from .ranking import rank
from .projections import project

def outcome(p, future):
    for c in future:
        stop=c.low<=p['invalidation'] if p['direction']=='bullish' else c.high>=p['invalidation']
        target=c.high>=p['target'] if p['direction']=='bullish' else c.low<=p['target']
        if stop: return 'stop'  # conservative same-bar ambiguity
        if target: return 'target'
    return 'unresolved'

def replay(rows, btc_rows, delay=30, horizon=6):
    btc={r.open_time:n for n,r in enumerate(btc_rows)}; out=[]
    for n in range(199,len(rows)-horizon):
        t=rows[n].open_time; j=btc.get(t,-1)
        if j<199: continue
        clock=t+timedelta(hours=4,seconds=delay)
        a=rows[:n+1]; b=btc_rows[:j+1]
        i=calculate(a,clock,delay); bi=calculate(b,clock,delay)
        st=structure(a,clock,delay); patterns=detect(a,st); r=rank(i,SimpleNamespace(liquid=True),st,patterns,bi)
        p=project(r,a[-1].close,i.atr) if r else None
        if p: out.append(dict(symbol=i.symbol,time=t,score=r['score'],patterns=[x['pattern'] for x in patterns],direction=p['direction'],outcome=outcome(p,rows[n+1:n+1+horizon])))
    return out
