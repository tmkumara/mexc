import json
from datetime import datetime, timezone
from decimal import Decimal
import pytest
from mexc_scanner import ai_bridge as b

@pytest.mark.parametrize('age,read_ok,action_ok', [(0,True,True),(900,True,True),(6227,True,False),(15300,True,False),(15301,False,False),(-1,False,False)])
def test_freshness(tmp_path, monkeypatch, age, read_ok, action_ok):
    now=1800000000
    monkeypatch.setattr(b.time,'time',lambda:now)
    (tmp_path/'summary.json').write_text(json.dumps({'as_of':datetime.fromtimestamp(now-age,timezone.utc).isoformat()}))
    if read_ok:
        _,meta=b.read_snapshot(tmp_path)
        assert meta['action_fresh'] is action_ok
    else:
        with pytest.raises(ValueError): b.read_snapshot(tmp_path)
    if action_ok: b.snapshot(tmp_path)
    else:
        with pytest.raises(ValueError): b.snapshot(tmp_path)
        with pytest.raises(ValueError): b.review(tmp_path,{})


def test_compact_projection():
    rows=[{'id':str(i),'score':i} for i in range(30)]
    s={'new_signals':rows,'ranked':rows,'research_alerts':rows,'geometric_patterns':{'large':'x'*100000}}
    result=b.compact_candidates(s)
    assert result['new_signals']==rows
    assert result['ranked']==list(reversed(rows))[:20]
    assert result['research_alerts']==list(reversed(rows))[:20]
    assert result['counts']=={'new_signals':30,'ranked':30,'research_alerts':30}
    assert len(json.dumps(result)) < len(json.dumps(s))
