from datetime import datetime, timezone, timedelta
from types import SimpleNamespace
from mexc_scanner.main_patterns.adapter import geometric
import pytest

def rows():
    t=datetime(2026,1,1,tzinfo=timezone.utc)
    return [SimpleNamespace(symbol="TEST_USDT",open_time=t+timedelta(hours=4*i),close_time=t+timedelta(hours=4*(i+1)),high=101,low=99,close=100,volume_contracts=100) for i in range(220)]

def test_geometric_flat():
    assert geometric(rows()) == []

def test_geometric_gap():
    with pytest.raises(ValueError,match="gap"): geometric(rows()[:100]+rows()[101:])
