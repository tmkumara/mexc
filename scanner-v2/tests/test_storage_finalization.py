import asyncio
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from time import perf_counter
import pytest
from mexc_scanner.config.settings import StorageSettings
from mexc_scanner.exchange.models import Contract, Candle, Ticker
from mexc_scanner.storage import operations as ops
from mexc_scanner.storage.database import connect, migrate
from mexc_scanner.storage.writer import Writer
from mexc_scanner.storage.repositories import put_contract, put_snapshot, get_checkpoint, epoch_ms
from mexc_scanner.storage.maintenance import backup_database, restore_database, prune_priority


def test_persistent_reconciliation_restart(tmp_path, monkeypatch):
    async def run():
        settings = StorageSettings(directory=str(tmp_path))
        symbol = 'BTC_USDT'
        contract = Contract(symbol=symbol, base_coin='BTC', quote_coin='USDT', settle_coin='USDT', contract_size=Decimal('0.0001'), future_type=1, state=0)
        clock = datetime(2026, 5, 1, 4, 1, tzinfo=timezone.utc)
        target = ops.expected_open(clock, 30)
        rows = [Candle(symbol=symbol, open_time=target-timedelta(hours=4*i), open=Decimal('1'), high=Decimal('2'), low=Decimal('1'), close=Decimal('2'), volume_contracts=Decimal('3')) for i in reversed(range(201))]
        class Client:
            async def get(self, path):
                assert path == '/api/v1/contract/ping'
                return epoch_ms(clock)
        async def fetch(client, requested):
            assert requested == symbol
            return tuple(rows)
        monkeypatch.setattr(ops, 'fetch_candles', fetch)
        key = 'confirmed:4h:' + symbol
        async with Writer(settings) as writer:
            await writer.submit(lambda db: put_contract(db, contract))
            start = perf_counter()
            assert await ops.reconcile_persistent(writer, Client(), symbol) == (201, True)
            elapsed = perf_counter()-start
            print(f'BENCHMARK initial reconciliation: {elapsed:.6f}s; {201/max(elapsed, 1e-9):.1f} candles/s')
        async with Writer(settings) as writer:
            start = perf_counter()
            assert await ops.reconcile_persistent(writer, Client(), symbol) == (0, False)
            print(f'BENCHMARK restart replay: {perf_counter()-start:.6f}s')
            original = tuple(rows)
            clock += timedelta(hours=4)
            rows.append(rows[-1].model_copy(update={'open_time': target+timedelta(hours=4)}))
            # Force a conflict after an earlier write in the same transaction.
            rows[-2] = rows[-2].model_copy(update={'close': Decimal('1')})
            with pytest.raises(ValueError):
                await ops.reconcile_persistent(writer, Client(), symbol)
            async with connect(settings) as db:
                assert await get_checkpoint(db,key) == epoch_ms(target)
                assert await ops.read_candles(db,symbol) == original
            rows[-2] = original[-1]
            assert await ops.reconcile_persistent(writer, Client(), symbol) == (1, True)
            assert await ops.reconcile_persistent(writer, Client(), symbol) == (0, False)
            stamp = datetime(2026,1,1,tzinfo=timezone.utc)
            ticker = Ticker(symbol=symbol,timestamp_ms=epoch_ms(stamp),last_price=Decimal('2'))
            async def snapshots(db):
                for kind in ('4h','priority','hourly'):
                    await put_snapshot(db,ticker,stamp,kind)
                    await put_snapshot(db,ticker,stamp,kind)
            await writer.submit(snapshots)
            backup = backup_database(tmp_path/settings.market_db,tmp_path/'archive.db')
            assert await writer.submit(lambda db: prune_priority(db,clock,90,evidence_archived=True)) == 1
        restored = restore_database(backup,tmp_path/'restored.db')
        async with connect(settings,restored) as db:
            await migrate(db)
            assert await get_checkpoint(db,key) == epoch_ms(target+timedelta(hours=4))
            assert len(await ops.read_candles(db,symbol)) == 202
            for kind in ('4h','priority','hourly'):
                assert len(await ops.read_snapshots(db,symbol,kind)) == 1
        async with connect(settings) as db:
            assert not await ops.read_snapshots(db,symbol,'priority')
            for kind in ('4h','hourly'):
                assert len(await ops.read_snapshots(db,symbol,kind)) == 1
    asyncio.run(run())