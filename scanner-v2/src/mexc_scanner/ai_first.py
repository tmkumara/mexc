"""AI-authored research plans; no exchange order access."""
import hashlib, json, time
from datetime import datetime, timedelta
from decimal import Decimal
from contextlib import closing
from . import ai_bridge as bridge


def symbol_context(directory, symbol):
    s, meta = bridge.read_snapshot(directory)
    if symbol not in s.get('ai_eligible', []):
        raise ValueError('symbol not eligible')
    return dict(meta, symbol=symbol, candles=s['dashboard_candles'][symbol], candle_columns=['open_time','open','high','low','close'], indicator=s['dashboard_indicators'][symbol], patterns=s.get('geometric_patterns',{}).get(symbol,[]), timeframes=s.get('timeframes',{}).get(symbol,{}), ranked=[r for r in s.get('ranked',[]) if r['symbol']==symbol])


def contract_risk(directory, symbol):
    s, meta=bridge.read_snapshot(directory)
    if symbol not in s.get('ai_eligible',[]): raise ValueError('symbol not eligible')
    return dict(meta,symbol=symbol,contract=s.get('contract_risk',{}).get(symbol,{}),liquidation_verified=False,limitation='Maintenance tiers, live mark price and position collateral not verified; no liquidation price asserted')


def submit(directory, body):
    digest,s=bridge.snapshot(directory)
    if body.get('snapshot')!=digest: raise ValueError('snapshot mismatch')
    symbol=body['symbol']; direction=body['direction']; reason=body['reason']
    if symbol not in s.get('ai_eligible',[]): raise ValueError('symbol not eligible')
    if not isinstance(reason,str) or not 1<=len(reason.strip())<=1800: raise ValueError('invalid reason')
    candles=s['dashboard_candles'][symbol]
    start=datetime.fromisoformat(candles[-1][0])+timedelta(hours=4)
    if start.tzinfo is None: raise ValueError('timezone required')
    # One immutable AI plan per symbol and completed candle, regardless of direction.
    key=hashlib.sha256(f'AI|{symbol}|{start.isoformat()}'.encode()).hexdigest()
    def price(x):
        d=Decimal(str(x))
        if not d.is_finite() or d<=0 or d.adjusted() not in range(-18,13): raise ValueError('invalid price')
        return str(d)
    c=dict(id=key,symbol=symbol,direction=direction,signal_time=start.isoformat(),entry=price(body['entry']),stop=price(body['stop']),targets=[price(t) for t in body['targets']],source='chatgpt_ai',status='research_only',trade_eligible=False,liquidation_verified=False,liquidation=None,patterns=[],reason=reason)
    bridge.notification_integrity(c)
    entry,stop=Decimal(c['entry']),Decimal(c['stop']); risk=abs(entry-stop)
    c['rr']=[str(abs(Decimal(t)-entry)/risk) for t in c['targets']]; c['stop_pct']=str(risk/entry*100)
    payload=bridge.canonical(dict(candidate=c,reason=reason))
    with closing(bridge.connect(directory)) as db, db:
        if not (directory/'runtime.db').is_file(): raise ValueError('runtime ledger missing')
        db.execute('ATTACH DATABASE ? AS runtime',(str(directory/'runtime.db'),))
        db.execute('BEGIN IMMEDIATE')
        old=db.execute('SELECT payload,state FROM reviews WHERE id=?',(key,)).fetchone()
        if old:
            if old[0]!=payload: raise ValueError('immutable AI plan conflict')
            return dict(id=key,state=old[1])
        if bridge.snapshot(directory)[0]!=digest: raise ValueError('snapshot changed')
        db.execute('INSERT INTO runtime.signals VALUES(?,?,?)',(key,bridge.canonical(dict(c,approved_at=datetime.now(start.tzinfo).isoformat())),bridge.canonical(dict(state='pending',targets_hit=0))))
        db.execute('INSERT INTO reviews VALUES(?,?,?,?,?,?)',(key,digest,payload,'APPROVE','queued',time.time()))
    return dict(id=key,state='queued')
