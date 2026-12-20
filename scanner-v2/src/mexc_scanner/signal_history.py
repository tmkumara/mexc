import asyncio, json, os
from pathlib import Path
from datetime import datetime, timezone, timedelta
from decimal import Decimal as D
from collections import Counter
from .config.settings import load_settings
from .exchange.http_client import MexcHttpClient
from .exchange.candles import fetch_candles, eligible_candles
from .market_structure import structure
from .patterns import detect

def assess(p, rows):
    t=datetime.fromisoformat(p['time']); future=[r for r in rows if r.open_time>t][:6]
    for i,r in enumerate(future):
        if r.open_time!=t+timedelta(hours=4*(i+1)): return 'unknown',None
        stop=r.low<=D(p['invalidation']) if p['direction']=='bullish' else r.high>=D(p['invalidation'])
        target=r.high>=D(p['target']) if p['direction']=='bullish' else r.low<=D(p['target'])
        if stop or target: return ('lost' if stop else 'won'),r.open_time.isoformat()
    return ('expired' if len(future)==6 else 'active'),None

async def refresh(directory=Path('output')):
    directory=Path(directory); s=load_settings('config/default.yaml'); delay=s.market.close_verification_delay_seconds
    ledger=directory/'signal-history.json'; old=json.loads(ledger.read_text(encoding='utf-8')) if ledger.exists() else []
    records={p['id']:p for p in old}; patterns=json.loads((directory/'task-0009-0012-patterns.json').read_text(encoding='utf-8')); ranks=json.loads((directory/'task-0009-0012-ranking.json').read_text(encoding='utf-8'))
    for p in json.loads((directory/'task-0009-0012-projections.json').read_text(encoding='utf-8')):
        if p['id'] not in records:
            records[p['id']]={**p,'patterns':[x for x in patterns if x['symbol']==p['symbol'] and x['time']==p['time']], 'score':next((x['score'] for x in ranks if x['symbol']==p['symbol'] and x['time']==p['time']),None),'status':'unknown'}
    async with MexcHttpClient(base_url=str(s.market.rest_base_url),timeout=s.market.request_timeout_seconds,requests_per_second=s.market.requests_per_second) as client:
        clock=datetime.fromtimestamp((await client.get('/api/v1/contract/ping'))/1000,timezone.utc)
        cache={}
        for p in records.values():
            if p['status'] in ('won','lost','expired') and p.get('candles'): continue
            try:
                symbol=p['symbol']; t=datetime.fromisoformat(p['time'])
                if symbol not in cache: cache[symbol]=eligible_candles(await fetch_candles(client,symbol),clock,delay)
                rows=cache[symbol]; prefix=[r for r in rows if r.open_time<=t]
                if not prefix or prefix[-1].open_time!=t: raise ValueError('Signal candle unavailable')
                p['status'],p['resolved_at']=assess(p,rows)
                p['candles']=[dict(time=r.open_time.isoformat(),open=str(r.open),high=str(r.high),low=str(r.low),close=str(r.close)) for r in rows if t-timedelta(hours=4*80)<=r.open_time<=t+timedelta(hours=24)]
                st=structure(prefix,t+timedelta(hours=4,seconds=delay),delay)
                p['reconstructed_events']=[e for e in st['events'] if e['time']==t and e['kind'] in ('BOS','CHoCH')]
                p['reconstructed_swings']=st['swings'][-12:]; p['checked_at']=clock.isoformat(); p.pop('error',None)
            except Exception as e: p['error']=type(e).__name__; p['status']='unknown'
    tmp=ledger.with_suffix('.tmp'); tmp.write_text(json.dumps(list(records.values()),default=str),encoding='utf-8'); os.replace(tmp,ledger)
    print(dict(Counter(p['status'] for p in records.values())))
if __name__=='__main__': asyncio.run(refresh())
