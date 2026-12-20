import json
from datetime import datetime, timezone
import pytest
from mexc_scanner.ai_bridge import snapshot, review, journal, report

def test_fail_closed(tmp_path):
    s={'as_of':datetime.now(timezone.utc).isoformat(),'new_signals':[{'id':'x','symbol':'BTC_USDT','direction':'bullish'}]}
    (tmp_path/'summary.json').write_text(json.dumps(s)); digest,_=snapshot(tmp_path)
    body={'snapshot':digest,'signal_id':'x','decision':'APPROVE','reason':'test'}
    assert review(tmp_path,body)=='held'
    assert review(tmp_path,body)=='held'
    with pytest.raises(ValueError): review(tmp_path,{**body,'decision':'REJECT'})

def test_stale(tmp_path):
    (tmp_path/'summary.json').write_text('{"as_of":"2000-01-01T00:00:00+00:00"}')
    with pytest.raises(ValueError): snapshot(tmp_path)

def test_journal(tmp_path):
    journal(tmp_path,dict(id='x',symbol='BTC_USDT',closed_at='2026-12-20T00:00:00+00:00',gross_pnl='10',fees='2',funding='-1'))
    assert report(tmp_path)['manual_monthly']['2026-12']['net_pnl']=='7'
