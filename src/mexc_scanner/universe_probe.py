"""Read-only bounded live discovery; no production database writes."""
import asyncio
from datetime import datetime, timezone
from mexc_scanner.config.settings import load_settings
from mexc_scanner.exchange.http_client import MexcHttpClient
from mexc_scanner.exchange.contracts import discover_contracts
from mexc_scanner.exchange.tickers import fetch_ticker_snapshot
from mexc_scanner.exchange.candles import fetch_candles, eligible_candles
from mexc_scanner.universe import evaluate, classify
from collections import Counter

async def main():
    s = load_settings('config/default.yaml')
    async with MexcHttpClient(base_url=str(s.market.rest_base_url),timeout=s.market.request_timeout_seconds,requests_per_second=s.market.requests_per_second) as client:
        contracts = await discover_contracts(client)
        print('Classification:', Counter(classify(c,{}) for c in contracts))
        print('Categories:', Counter(t for c in contracts for t in c.categories))
        c = next(c for c in contracts if c.symbol == 'BTC_USDT')
        clock = datetime.fromtimestamp((await client.get('/api/v1/contract/ping'))/1000,timezone.utc)
        snapshot = await fetch_ticker_snapshot(client)
        rows = eligible_candles(await fetch_candles(client,c.symbol),clock,s.market.close_verification_delay_seconds)
        t = next((t for t in snapshot.tickers if t.symbol == c.symbol),None)
        d = evaluate(c,t,rows,clock,delay=s.market.close_verification_delay_seconds)
        print(d)
        if not d.full:
            raise RuntimeError('BTC data quality acceptance failed')

if __name__ == '__main__':
    asyncio.run(main())
