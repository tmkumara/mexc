import pytest
from mexc_scanner.intelligence import validated, trend, regime, review

def test_closed_candles():
    raw=dict(time=[3600,7200],open=[1,1],high=[2,2],low=[1,1],close=[2,2],vol=[0,1])
    assert len(validated(raw,3600,7200))==1
    raw['high'][0]=0
    with pytest.raises(ValueError): validated(raw,3600,7200)

def test_trend():
    assert trend(list(range(1,251)))=='bullish'
    assert trend(list(range(250,0,-1)))=='bearish'
    assert trend([1]*10)=='unknown'

def test_regime_coverage():
    assert regime({}, {'BTC_USDT'}, 'bullish')['regime']=='unknown'

def test_review_fails_closed():
    s=dict(direction='bullish',stop_pct='2',liquidation_verified=False)
    r=review(s,[dict(direction='bullish',status='broken_out')],dict(regime='bullish'))
    assert r['status']=='WATCH' and not r['telegram_eligible']


def test_mexc_interval_mapping():
    from mexc_scanner.intelligence import FRAMES
    assert FRAMES['1H'] == ('Min60', 3600, 300)
    assert FRAMES['1D'][0] == 'Day1'
