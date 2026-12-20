"""Closed-candle multi-timeframe cache and research eligibility policy."""
import sqlite3, math, re
from datetime import datetime, timezone
from decimal import Decimal

FRAMES={'1H':('Min60',3600,300),'1D':('Day1',86400,250)}

def validated(raw, step, cutoff):
    keys=('time','open','high','low','close','vol')
    if not isinstance(raw,dict) or any(not isinstance(raw.get(k),list) for k in keys) or len({len(raw[k]) for k in keys})!=1: raise ValueError('invalid arrays')
    out=[]; prev=-1
    for t,*values in zip(*(raw[k] for k in keys)):
        if type(t) is not int or t<=prev or t%step: raise ValueError('invalid candle time')
        prev=t; o,h,l,c,v=map(float,values)
        if not all(math.isfinite(x) for x in (o,h,l,c,v)) or min(o,h,l,c)<=0 or v<0 or h<max(o,l,c) or l>min(o,h,c): raise ValueError('invalid OHLCV')
        if t+step<=cutoff: out.append((t,o,h,l,c,v))
    return out

def ema(values,n):
    if len(values)<n: return None
    x=sum(values[:n])/n
    for v in values[n:]: x+=(v-x)*2/(n+1)
    return x

def trend(values):
    a,b=ema(values,50),ema(values,200)
    if b is None: return 'unknown'
    return 'bullish' if values[-1]>a>b else 'bearish' if values[-1]<a<b else 'mixed'

async def collect(client,db,symbols,clock,delay):
    db.execute('CREATE TABLE IF NOT EXISTS timeframe_candles(symbol TEXT,frame TEXT,t INTEGER,o REAL,h REAL,l REAL,c REAL,v REAL,PRIMARY KEY(symbol,frame,t))')
    result={}; errors={}; cutoff=int(clock.timestamp())-delay
    for symbol in sorted(symbols):
        if not re.fullmatch(r'[A-Z0-9]+_[A-Z0-9]+',symbol): continue
        result[symbol]={}
        for frame,(interval,step,limit) in FRAMES.items():
            try:
                end=cutoff//step*step; first=end-limit*step
                cached=db.execute('SELECT t FROM timeframe_candles WHERE symbol=? AND frame=? AND t>=? AND t<? ORDER BY t',(symbol,frame,first,end)).fetchall()
                times=[x[0] for x in cached]
                contiguous=bool(times) and times[0]==first and all(b-a==step for a,b in zip(times,times[1:]))
                start=max(first,times[-1]-step) if contiguous else first
                if not contiguous or times[-1]!=end-step:
                    raw=await client.get('/api/v1/contract/kline/'+symbol,params={'interval':interval,'start':start,'end':end})
                    rows=validated(raw,step,cutoff)
                    db.executemany('INSERT OR REPLACE INTO timeframe_candles VALUES (?,?,?,?,?,?,?,?)',[(symbol,frame,*r) for r in rows if first<=r[0]<end])
                db.execute('DELETE FROM timeframe_candles WHERE symbol=? AND frame=? AND t<?',(symbol,frame,first))
                rows=db.execute('SELECT t,c FROM timeframe_candles WHERE symbol=? AND frame=? AND t>=? AND t<? ORDER BY t',(symbol,frame,first,end)).fetchall()
                if len(rows)<200 or rows[-1][0]!=end-step or any(b[0]-a[0]!=step for a,b in zip(rows,rows[1:])): raise ValueError('stale, short or discontinuous history')
                values=[r[1] for r in rows]; e50=ema(values,50)
                result[symbol][frame]=dict(open_time=datetime.fromtimestamp(rows[-1][0],timezone.utc).isoformat(),count=len(rows),trend=trend(values),close=values[-1],ema50=e50,ema200=ema(values,200),above_ema50=values[-1]>e50)
            except Exception as exc: errors[symbol+'/'+frame]=type(exc).__name__+': '+str(exc)[:120]
    return result,errors

def regime(frames,selected,btc4):
    btc=frames.get('BTC_USDT',{}); daily=[frames[s]['1D']['above_ema50'] for s in selected if '1D' in frames.get(s,{})]; breadth=sum(daily)/len(daily) if daily else None
    trends=[btc.get(f,{}).get('trend') for f in ('1H','1D')]+[btc4]
    complete=len(daily)>=20 and len(daily)>=.8*len(selected) and all(t in ('bullish','bearish','mixed') for t in trends)
    state='unknown' if not complete else 'bullish' if all(t=='bullish' for t in trends) and breadth>.6 else 'bearish' if all(t=='bearish' for t in trends) and breadth<.4 else 'mixed'
    return dict(regime=state,btc_trends=trends,daily_breadth=breadth,daily_coverage=len(daily),expected=len(selected))

def alerts(symbol,geometry,indicator):
    out=[dict(symbol=symbol,kind='pattern_'+str(p['status']),pattern=p['pattern'],direction=p['direction'],trigger=p['trigger'],score=p['score']) for p in geometry if p['status'] in ('forming','confirmed','breakout','broken_out','broken_out')]
    if abs(indicator.price_change_4h)>=Decimal('5') and indicator.relative_volume is not None and indicator.relative_volume>=Decimal('1.5'): out.append(dict(symbol=symbol,kind='strong_move',change_pct=str(indicator.price_change_4h)))
    return out

def review(signal,geometry,market):
    matching=[p for p in geometry if p['direction']==signal['direction'] and p['status'] in ('confirmed','breakout','broken_out')]
    reasons=[]
    if not matching: reasons.append('no confirmed geometric breakout')
    if market['regime']!=signal['direction']: reasons.append('market alignment not confirmed')
    if Decimal(signal['stop_pct'])>=5: reasons.append('stop distance unsuitable for 20x')
    if not signal['liquidation_verified']: reasons.append('liquidation not verified')
    return dict(status='WATCH' if reasons else 'AI_REVIEW_PENDING',reasons=reasons,telegram_eligible=False)
