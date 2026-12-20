import asyncio,json,os
from pathlib import Path
from datetime import datetime,timezone
from collections import defaultdict
from .config.settings import load_settings
from .exchange.http_client import MexcHttpClient
from .exchange.candles import fetch_candles,eligible_candles

def stats(rows):
    result=defaultdict(lambda:dict(won=0,resolved=0,total=0))
    for r in rows:
        for name in set(r.get('patterns',[])):
            a=result[name];a['total']+=1
            if r['outcome'] in ('target','stop'): a['resolved']+=1;a['won']+=r['outcome']=='target'
    return dict(result)

async def refresh():
    directory=Path('output'); patterns=json.loads((directory/'task-0009-0012-patterns.json').read_text(encoding='utf-8')); s=load_settings('config/default.yaml'); candles={}; errors={}
    async with MexcHttpClient(base_url=str(s.market.rest_base_url),timeout=s.market.request_timeout_seconds,requests_per_second=s.market.requests_per_second) as client:
        clock=datetime.fromtimestamp((await client.get('/api/v1/contract/ping'))/1000,timezone.utc)
        for symbol in sorted({p['symbol'] for p in patterns}):
            try:
                rows=eligible_candles(await fetch_candles(client,symbol),clock,s.market.close_verification_delay_seconds)
                times=[datetime.fromisoformat(p['time']) for p in patterns if p['symbol']==symbol]; from datetime import timedelta
                candles[symbol]=[dict(time=r.open_time.isoformat(),open=str(r.open),high=str(r.high),low=str(r.low),close=str(r.close)) for r in rows if min(times)-timedelta(hours=4*100)<=r.open_time<=max(times)+timedelta(hours=24)]
            except Exception as e: errors[symbol]=type(e).__name__
    history=json.loads((directory/'task-0015-outcomes.json').read_text(encoding='utf-8')); payload=dict(candles=candles,stats=stats(history),errors=errors); tmp=directory/'pattern-charts.tmp';tmp.write_text(json.dumps(payload),encoding='utf-8');os.replace(tmp,directory/'pattern-charts.json');print(dict(symbols=len(candles),errors=errors,tagged_patterns=len(payload['stats'])))
if __name__=='__main__': asyncio.run(refresh())
