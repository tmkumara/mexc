import json
from datetime import datetime, timezone
import pytest
from mexc_scanner.batch_context import overview, batch


def test_batch_snapshot(tmp_path):
    s=dict(as_of=datetime.now(timezone.utc).isoformat(), ai_eligible=['BTC_USDT'], ranked=[dict(symbol=str(i)) for i in range(52)], dashboard_candles={'BTC_USDT':[['t','1','2','1','2']]*70}, dashboard_indicators={'BTC_USDT':{}})
    (tmp_path/'summary.json').write_text(json.dumps(s))
    o=overview(tmp_path)
    assert len(o['ranked'])==52
    b=batch(tmp_path,['BTC_USDT'],o['snapshot'])
    assert len(b['symbols']['BTC_USDT']['candles'])==60
    assert b['symbols']['BTC_USDT']['liquidation_verified'] is False
    for symbols,digest in [(['BTC_USDT'],'bad'),(['OTHER'],o['snapshot']),(['BTC_USDT']*2,o['snapshot']),([],o['snapshot'])]:
        with pytest.raises(ValueError): batch(tmp_path,symbols,digest)
