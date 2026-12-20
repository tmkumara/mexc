from mexc_scanner.analysis_stats import metrics, report
import json

def test_resolved_metrics():
    assert metrics(['target','stop','unresolved'])==dict(won=1,lost=1,resolved=2,rate=50,total=3)
    assert metrics(['active'])['rate'] is None

def test_report(tmp_path):
    (tmp_path/'task-0015-outcomes.json').write_text(json.dumps([dict(symbol='X',outcome='target')]))
    assert report(tmp_path)['symbols']['X']['rate']==100
    assert report(tmp_path)['live']['rate'] is None
