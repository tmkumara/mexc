import asyncio
from datetime import datetime, timezone
from decimal import Decimal
import pytest
from mexc_scanner.config.settings import StorageSettings
from mexc_scanner.exchange.models import Contract,Candle
from mexc_scanner.storage.database import connect,migrate,transaction
from mexc_scanner.storage.repositories import put_contract,put_candle,put_checkpoint,get_checkpoint
from mexc_scanner.storage.writer import Writer


def test_storage_roundtrip(tmp_path):
    async def run():
        settings = StorageSettings(directory=str(tmp_path))
        contract = Contract(symbol='BTC_USDT',base_coin='BTC',quote_coin='USDT',settle_coin='USDT',contract_size=Decimal('0.0001'),future_type=1,state=0)
        candle = Candle(symbol=contract.symbol,open_time=datetime(2026,1,1,tzinfo=timezone.utc),open=Decimal('1.000000000000000001'),high=Decimal('2'),low=Decimal('1'),close=Decimal('2'),volume_contracts=Decimal('3'))
        clock = datetime(2026,1,1,4,1,tzinfo=timezone.utc)
        async with Writer(settings) as writer:
            async def save(db):
                await put_contract(db,contract)
                assert await put_candle(db,candle,clock)
                await put_checkpoint(db,'BTC',1,2)
            await writer.submit(save)
            assert not await writer.submit(lambda db: put_candle(db,candle,clock))
            async def fail(db):
                await put_checkpoint(db,'BTC',3,4)
                await put_candle(db,candle.model_copy(update={'close':Decimal('1')}),clock)
            with pytest.raises(ValueError):
                await writer.submit(fail)
        async with connect(settings) as db:
            await migrate(db)
            assert await get_checkpoint(db,'BTC') == 1
            async with db.execute('SELECT open FROM candles') as cur:
                assert (await cur.fetchone())[0] == str(candle.open)
    asyncio.run(run())
