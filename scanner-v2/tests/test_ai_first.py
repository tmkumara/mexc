import json, sqlite3
from datetime import datetime, timezone, timedelta
import pytest
from mexc_scanner.ai_first import submit, symbol_context
from mexc_scanner.ai_bridge import snapshot

def test_ai_plan(tmp_path):
    now=datetime.now(timezone.utc)
    s=dict(as_of=now.isoformat(),ai_eligible=['BTC_USDT'],dashboard_candles={'BTC_USDT':[[(now-timedelta(hours=4)).isoformat(),'100','101','99','100']]},dashboard_indicators={'BTC_USDT':{}})
    (tmp_path/'summary.json').write_text(json.dumps(s))
    with sqlite3.connect(tmp_path/'runtime.db') as db:
        db.execute('CREATE TABLE signals(id TEXT PRIMARY KEY,payload TEXT,outcome TEXT)')
    digest,_=snapshot(tmp_path)
    body=dict(snapshot=digest,symbol='BTC_USDT',direction='bullish',entry='100',stop='95',targets=['105','110','120'],reason='Hypothetical test only')
    assert symbol_context(tmp_path,'BTC_USDT')['snapshot']==digest
    result=submit(tmp_path,body)
    assert result['state']=='queued'
    assert submit(tmp_path,body)==result
    with pytest.raises(ValueError): submit(tmp_path,dict(body,stop='96'))
    with pytest.raises(ValueError): submit(tmp_path,dict(body,symbol='UNKNOWN'))
    with pytest.raises(ValueError): submit(tmp_path,dict(body,snapshot='wrong'))
    with pytest.raises(ValueError): submit(tmp_path,dict(body,stop='105'))
    with sqlite3.connect(tmp_path/'runtime.db') as db:
        assert db.execute('SELECT count(*) FROM signals').fetchone()[0]==1
