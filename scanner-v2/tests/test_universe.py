import asyncio
from datetime import datetime, timezone, timedelta
from decimal import Decimal as D
import pytest
from mexc_scanner.exchange.models import Contract, Ticker, Candle
from mexc_scanner.universe import evaluate, persist
from mexc_scanner.storage.writer import Writer
from mexc_scanner.config.settings import StorageSettings
from mexc_scanner.storage.repositories import epoch_ms


def test_universe(tmp_path):
    clock = datetime(2026, 5, 1, 4, 1, tzinfo=timezone.utc)
    c = Contract(symbol='BTC_USDT',base_coin='BTC',quote_coin='USDT',settle_coin='USDT',contract_size=D('1'),future_type=1,state=0)
    t = Ticker(symbol=c.symbol,timestamp_ms=epoch_ms(clock),last_price=D('100'),turnover_24h=D('1000000'),open_interest_contracts=D('5000'),bid=D('99.9'),ask=D('100.1'))
    rows = tuple(Candle(symbol=c.symbol,open_time=clock.replace(hour=0,minute=0)-timedelta(hours=4*i),open=D('100'),high=D('100'),low=D('100'),close=D('100'),volume_contracts=D('1')) for i in reversed(range(200)))
    d = evaluate(c,t,rows,clock,priority_symbols=(c.symbol,))
    assert d.full and d.liquid and d.priority and d.benchmark
    low = evaluate(c,t.model_copy(update={'turnover_24h':D('1')}),rows,clock)
    assert low.full and not low.liquid and low.benchmark
    assert not evaluate(c,t,rows[:-1],clock).full
    assert not evaluate(c,t.model_copy(update={'timestamp_ms':epoch_ms(clock)-120001}),rows,clock).full
    assert not evaluate(c.model_copy(update={'categories':('stocks',)}),t,rows,clock).full
    unknown = c.model_copy(update={'symbol':'XYZ_USDT','base_coin':'XYZ'})
    assert evaluate(unknown,None,(),clock).classification == 'review'
    async def run():
        async with Writer(StorageSettings(directory=str(tmp_path))) as w:
            await persist(w,clock,[c],[d])
            await persist(w,clock,[c],[d])
            with pytest.raises(ValueError):
                await persist(w,clock,[c],[low])
            async def count(db):
                async with db.execute('SELECT count(*) FROM universe_snapshots') as cur:
                    return (await cur.fetchone())[0]
            assert await w.submit(count) == 1
    asyncio.run(run())
