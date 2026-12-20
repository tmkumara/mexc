from datetime import datetime, timezone, timedelta
from decimal import Decimal as D
from types import SimpleNamespace
from mexc_scanner.runtime_scan import outcome, monthly

def test_runtime_trigger_horizon():
    t=datetime(2026,12,1,tzinfo=timezone.utc)
    s=dict(signal_time=t.isoformat(),entry='100',stop='95',targets=['105','110','115'],direction='bullish')
    rows=[SimpleNamespace(open_time=t+timedelta(hours=4*i),close_time=t+timedelta(hours=4*(i+1)),low=D('101' if i<40 else '99'),high=D('102')) for i in range(43)]
    assert outcome(s,rows,rows[-1].close_time)['state']=='triggered'
    rows[-1].high=D('116')
    assert outcome(s,rows,rows[-1].close_time)['state']=='target3'

def test_runtime_monthly_empty():
    assert monthly([])=={}
