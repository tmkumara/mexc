"""Causal closed-candle structure baseline; no trade signals."""
from datetime import timedelta
from decimal import Decimal as D, localcontext
from mexc_scanner.exchange.reconciliation import expected_open


def structure(rows, clock, delay=30, wing=2, atr_fraction=D('0.10'), *, left=None, right=None):
    rows=tuple(rows)
    left = wing if left is None else left
    right = wing if right is None else right
    if any(type(width) is not int or not 1 <= width <= 20 for width in (left, right)):
        raise ValueError('Invalid pivot window')
    if not atr_fraction.is_finite() or atr_fraction < 0:
        raise ValueError('Invalid policy')
    if not rows or clock.utcoffset() is None or rows[-1].open_time!=expected_open(clock,delay):
        raise ValueError('Missing or stale history')
    if any(r.symbol!=rows[0].symbol or not r.eligible_for_verification(clock,delay) for r in rows):
        raise ValueError('Mixed or unconfirmed candles')
    if any(b.open_time-a.open_time!=timedelta(hours=4) for a,b in zip(rows,rows[1:])):
        raise ValueError('History gap')
    swings=[]; events=[]; levels={}; consumed=set(); trend='unknown'; tr=[]; atr=None
    with localcontext() as ctx:
        ctx.prec=34
        for i,r in enumerate(rows):
            if i:
                prev=rows[i-1].close
                tr.append(max(r.high-r.low,abs(r.high-prev),abs(r.low-prev)))
                if len(tr)==14: atr=sum(tr,D(0))/14
                elif len(tr)>14: atr=(atr*13+tr[-1])/14
            # Break only previously confirmed levels, using prior ATR.
            if i and prior_atr is not None:
                for side in ('high','low'):
                    level=levels.get(side)
                    if level is None: continue
                    key=(side,level['pivot_time'])
                    if key in consumed: continue
                    p=level['price']; direction='bullish' if side=='high' else 'bearish'
                    wick=r.high>p if side=='high' else r.low<p
                    close=r.close>p+prior_atr*atr_fraction if side=='high' else r.close<p-prior_atr*atr_fraction
                    if close:
                        kind='initial_break' if trend=='unknown' else 'BOS' if trend==direction else 'CHoCH'
                        events.append(dict(symbol=r.symbol,time=r.open_time,kind=kind,direction=direction,level=p,pivot_time=level['pivot_time']))
                        consumed.add(key); trend=direction
                    elif wick:
                        events.append(dict(symbol=r.symbol,time=r.open_time,kind='wick_probe',direction=direction,level=p,pivot_time=level['pivot_time']))
            prior_atr=atr
            if i < left + right: continue
            j=i-right; pivot=rows[j]; neighbors=rows[j-left:j]+rows[j+1:i+1]
            for side in ('high','low'):
                p=getattr(pivot,side)
                if not all(p>n.high if side=='high' else p<n.low for n in neighbors): continue
                old=levels.get(side)
                label=('H' if side=='high' else 'L') if old is None else ('HH' if p>old['price'] else 'LH' if p<old['price'] else 'EH') if side=='high' else ('HL' if p>old['price'] else 'LL' if p<old['price'] else 'EL')
                level=dict(symbol=r.symbol,side=side,price=p,pivot_time=pivot.open_time,confirmed_at=r.open_time,label=label)
                swings.append(level); levels[side]=level
    return dict(symbol=rows[0].symbol,open_time=rows[-1].open_time,trend=trend,swings=swings,events=events)
