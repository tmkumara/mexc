import asyncio
import subprocess
import sys
import sqlite3
from datetime import datetime, timezone, timedelta
from time import perf_counter
from mexc_scanner.config.settings import load_settings, StorageSettings
from mexc_scanner.storage.runtime import reconcile_once
from mexc_scanner.storage.database import connect
from mexc_scanner.storage.operations import read_candles
from mexc_scanner.storage.repositories import get_checkpoint


def test_runtime(tmp_path):
    settings = load_settings('config/default.yaml').model_copy(update={'storage': StorageSettings(directory=str(tmp_path))})
    clock = datetime(2026, 5, 1, 4, 1, tzinfo=timezone.utc)
    target = clock.replace(hour=0, minute=0)
    times = [int((target-timedelta(hours=4*i)).timestamp()) for i in reversed(range(2000))]
    class Client:
        async def get(self, path, params=None):
            if path.endswith('/detail/country'):
                return [dict(symbol='BTC_USDT',baseCoin='BTC',quoteCoin='USDT',settleCoin='USDT',contractSize='0.0001',futureType=1,state=0)]
            if path.endswith('/ping'):
                return int(clock.timestamp()*1000)
            assert path.endswith('/kline/BTC_USDT')
            return dict(time=times,open=[1]*2000,high=[2]*2000,low=[1]*2000,close=[2]*2000,vol=[3]*2000)
    async def scenario():
        start = perf_counter()
        assert await reconcile_once(settings, Client(), 'BTC_USDT') == (2000, True)
        print('Bulk reconciliation seconds:', perf_counter()-start)
        assert await reconcile_once(settings, Client(), 'BTC_USDT') == (0, False)
        async with connect(settings.storage) as db:
            start = perf_counter()
            assert len(await read_candles(db,'BTC_USDT')) == 2000
            print('Bulk read seconds:', perf_counter()-start)
            assert await get_checkpoint(db,'confirmed:4h:BTC_USDT') == int(target.timestamp()*1000)
    asyncio.run(scenario())
    print('Database bytes:', (tmp_path/'market.db').stat().st_size)


def test_abrupt_exit(tmp_path):
    path = tmp_path/'market.db'
    code = """
import asyncio, os, sys
from mexc_scanner.config.settings import StorageSettings
from mexc_scanner.storage.writer import Writer
from mexc_scanner.storage.repositories import put_checkpoint
async def run():
    async with Writer(StorageSettings(directory=sys.argv[1])) as writer:
        await writer.submit(lambda db: put_checkpoint(db,'committed',1,2))
        async def interrupted(db):
            await put_checkpoint(db,'committed',3,4)
            await put_checkpoint(db,'uncommitted',5,6)
            os._exit(73)
        await writer.submit(interrupted)
asyncio.run(run())
"""
    result = subprocess.run([sys.executable,'-c',code,str(tmp_path)],timeout=30)
    assert result.returncode == 73
    async def verify():
        from mexc_scanner.storage.writer import Writer
        settings = StorageSettings(directory=str(tmp_path))
        async with Writer(settings) as writer:
            assert await writer.submit(lambda db: get_checkpoint(db,'committed')) == 1
            assert await writer.submit(lambda db: get_checkpoint(db,'uncommitted')) is None
    asyncio.run(verify())
    with sqlite3.connect(path) as db:
        assert db.execute('PRAGMA integrity_check').fetchall() == [('ok',)]