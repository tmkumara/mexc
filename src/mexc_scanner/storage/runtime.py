"""Explicit one-shot REST reconciliation; no automatic scheduler."""
import argparse
import asyncio
from mexc_scanner.config.settings import load_settings
from mexc_scanner.exchange.contracts import discover_contracts
from mexc_scanner.exchange.http_client import MexcHttpClient
from .writer import Writer
from .repositories import put_contract
from .operations import reconcile_persistent

async def reconcile_once(settings, client, symbol):
    contracts = await discover_contracts(client)
    contract = next((c for c in contracts if c.symbol == symbol), None)
    if contract is None or contract.state != 0 or contract.quote_coin != 'USDT' or contract.settle_coin != 'USDT' or contract.future_type != 1:
        raise ValueError('Ineligible contract')
    async with Writer(settings.storage) as writer:
        await writer.submit(lambda db: put_contract(db, contract))
        return await reconcile_persistent(writer, client, symbol, delay_seconds=settings.market.close_verification_delay_seconds)

async def run(settings, symbol):
    async with MexcHttpClient(base_url=str(settings.market.rest_base_url), timeout=settings.market.request_timeout_seconds, requests_per_second=settings.market.requests_per_second) as client:
        return await reconcile_once(settings, client, symbol)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', required=True)
    parser.add_argument('--symbol', required=True)
    args = parser.parse_args()
    settings = load_settings(args.config)
    if settings.app.environment not in ('development', 'research'):
        parser.error('Development/research only')
    print(asyncio.run(run(settings, args.symbol)))

if __name__ == '__main__':
    main()