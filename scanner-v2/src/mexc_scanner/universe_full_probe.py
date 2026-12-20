import asyncio
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from tempfile import TemporaryDirectory
from pathlib import Path
import csv
from mexc_scanner.config.settings import load_settings
from mexc_scanner.exchange.http_client import MexcHttpClient
from mexc_scanner.exchange.contracts import discover_contracts
from mexc_scanner.exchange.tickers import fetch_ticker_snapshot
from mexc_scanner.exchange.candles import fetch_candles, eligible_candles
from mexc_scanner.universe import Policy, classify, evaluate, persist
from mexc_scanner.storage.writer import Writer
from mexc_scanner.storage.database import connect

async def scan():
    s=load_settings('config/default.yaml')
    u=s.universe
    policy=Policy(Decimal(u.turnover),Decimal(u.oi),Decimal(u.spread_pct),u.candles,u.age_seconds)
    delay=s.market.close_verification_delay_seconds
    async with MexcHttpClient(base_url=str(s.market.rest_base_url),timeout=s.market.request_timeout_seconds,requests_per_second=s.market.requests_per_second) as client:
        contracts=await discover_contracts(client)
        histories={}
        errors={}
        for c in contracts:
            if classify(c,u.overrides)!='crypto' or (c.state,c.future_type,c.quote_coin,c.settle_coin)!=(0,1,'USDT','USDT'):
                continue
            try:
                histories[c.symbol]=await fetch_candles(client,c.symbol)
            except Exception as exc:
                errors[c.symbol]=type(exc).__name__
        snapshot=await fetch_ticker_snapshot(client)
        clock=datetime.fromtimestamp((await client.get('/api/v1/contract/ping'))/1000,timezone.utc)
        tickers={t.symbol:t for t in snapshot.tickers}
        decisions=[evaluate(c,tickers.get(c.symbol),eligible_candles(histories.get(c.symbol,()),clock,delay),clock,overrides=u.overrides,policy=policy,delay=delay) for c in contracts]
    with Path('output/task-0005-full-universe.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f); w.writerow(['symbol','classification','full','liquid','priority','reasons','history_error'])
        for d in decisions: w.writerow([d.symbol,d.classification,d.full,d.liquid,d.priority,';'.join(d.reasons),errors.get(d.symbol,'')])
    print('Classification:',Counter(d.classification for d in decisions))
    print('Full:',sum(d.full for d in decisions),'Liquid:',sum(d.liquid for d in decisions),'History errors:',len(errors))
    with TemporaryDirectory() as tmp:
        storage=s.storage.model_copy(update={'directory':tmp})
        async with Writer(storage) as writer:
            await persist(writer,clock,contracts,decisions)
            await persist(writer,clock,contracts,decisions)
        async with connect(storage) as db:
            async with db.execute('SELECT count(*) FROM universe_snapshots') as cur:
                assert (await cur.fetchone())[0]==len(contracts)
    assert any(d.benchmark and d.full for d in decisions), 'BTC acceptance failed'
    assert not errors, 'History requests failed; review CSV'
    print('Snapshot persistence and replay PASS (temporary database)')

if __name__=='__main__':
    asyncio.run(scan())
