import asyncio
from datetime import datetime, timezone
from decimal import Decimal
import pytest
from mexc_scanner.config.settings import StorageSettings
from mexc_scanner.exchange.models import Contract,Candle,Ticker
from mexc_scanner.storage.database import connect,migrate
from mexc_scanner.storage.writer import Writer
from mexc_scanner.storage.repositories import put_contract,put_candle,put_snapshot
from mexc_scanner.storage.operations import read_contract,read_candles,read_snapshots
from mexc_scanner.storage.maintenance import backup_database,restore_database,prune_priority


def test_backup_restore_retention(tmp_path):
    async def run():
        settings = StorageSettings(directory=str(tmp_path))
        contract = Contract(symbol='BTC_USDT',base_coin='BTC',quote_coin='USDT',settle_coin='USDT',contract_size=Decimal('0.0001'),future_type=1,state=0)
        stamp = datetime(2026,1,1,tzinfo=timezone.utc)
        clock = datetime(2026,5,1,tzinfo=timezone.utc)
        candle = Candle(symbol=contract.symbol,open_time=stamp,open=Decimal('1'),high=Decimal('2'),low=Decimal('1'),close=Decimal('2'),volume_contracts=Decimal('3'))
        ticker = Ticker(symbol=contract.symbol,timestamp_ms=int(stamp.timestamp()*1000),last_price=Decimal('2'))
        async with Writer(settings) as writer:
            async def save(db):
                await put_contract(db,contract)
                await put_candle(db,candle,clock)
                for kind in ('4h','priority','hourly'):
                    await put_snapshot(db,ticker,stamp,kind)
            await writer.submit(save)
            with pytest.raises(ValueError):
                await writer.submit(lambda db: prune_priority(db,clock,90))
            assert await writer.submit(lambda db: prune_priority(db,clock,90,evidence_archived=True)) == 1
        backup = backup_database(tmp_path/'market.db',tmp_path/'backup.db')
        restored = restore_database(backup,tmp_path/'restored.db')
        with pytest.raises(FileExistsError):
            restore_database(backup,restored)
        async with connect(settings,restored) as db:
            await migrate(db)
            assert await read_contract(db,contract.symbol) == contract
            assert await read_candles(db,contract.symbol) == (candle,)
            assert not await read_snapshots(db,contract.symbol,'priority')
            assert (await read_snapshots(db,contract.symbol,'4h'))[0][1] == ticker
            assert (await read_snapshots(db,contract.symbol,'hourly'))[0][1] == ticker
    asyncio.run(run())
