import asyncio
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock
import pytest
from mexc_scanner.exchange.reconciliation import CandleReconciler, expected_open

BASE = datetime(2026, 12, 18, 12, tzinfo=timezone.utc)

@pytest.mark.parametrize("seconds,hours", [(0,-8),(29,-8),(30,-4),(14430,0)])
def test_boundary(seconds,hours):
    assert expected_open(BASE+timedelta(seconds=seconds)) == BASE+timedelta(hours=hours)


def client_for(offsets):
    client = AsyncMock()
    data = dict(time=[int((BASE+timedelta(hours=h)).timestamp()) for h in offsets])
    for k,v in dict(open=100,high=110,low=90,close=105,vol=1).items():
        data[k] = [v]*len(offsets)
    async def get(path, **kwargs):
        return int((BASE+timedelta(seconds=30)).timestamp()*1000) if path.endswith('/ping') else data
    client.get.side_effect = get
    return client


def test_confirm_and_dedup():
    async def run():
        r = CandleReconciler()
        c = client_for([-8,-4,0])
        rows = await r.reconcile(c,'BTC_USDT',min_count=2)
        assert len(rows)==2 and rows[-1].open_time==BASE-timedelta(hours=4)
        assert await r.reconcile(c,'BTC_USDT',min_count=2) is None
    asyncio.run(run())

@pytest.mark.parametrize("offsets", [[-12,-8],[-12,-4],[-4]])
def test_invalid_history(offsets):
    r = CandleReconciler()
    with pytest.raises(ValueError):
        asyncio.run(r.reconcile(client_for(offsets),'BTC_USDT',min_count=2))
    assert not r.confirmed
