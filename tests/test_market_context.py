from datetime import datetime, timezone, timedelta
from decimal import Decimal as D
from types import SimpleNamespace
import pytest
from mexc_scanner.market_context import context
from mexc_scanner.indicators import zone


def item(symbol='BTC_USDT', rsi=65, ret=2, atr=2, time=None):
    return SimpleNamespace(symbol=symbol, rsi=D(rsi), zone=zone(D(rsi)), atr_pct=D(atr), price_change_4h=D(ret), price_change_24h=D(ret), open_time=time or datetime(2026,1,1,tzinfo=timezone.utc))

@pytest.mark.parametrize('rsi,ret,expected', [(65,2,'bullish'),(35,-2,'bearish'),(65,-2,'neutral'),(50,2,'neutral')])
def test_trend(rsi,ret,expected):
    assert context([item(rsi=rsi,ret=ret)])['btc_trend']==expected

@pytest.mark.parametrize('atr,expected', [(0,'low'),(1,'normal'),(3,'high')])
def test_volatility(atr,expected):
    assert context([item(atr=atr)])['btc_volatility']==expected

def test_relative():
    result=context([item(),item('ALT',ret=4)])
    assert abs(result['relative'][0]['relative_24h']-D('1.96078431372549')) < D('1e-12')
    assert result['risk_context']=='insufficient_data'

@pytest.mark.parametrize('ret,expected', [(2,'risk_on'),(-2,'risk_off')])
def test_risk(ret,expected):
    rows=[item()]+[item(str(i),ret=ret) for i in range(20)]
    assert context(rows)['risk_context']==expected
    assert context(rows)==context(reversed(rows))

def test_missing_btc():
    with pytest.raises(ValueError): context([item('ALT')])

def test_duplicate():
    with pytest.raises(ValueError): context([item(),item()])

def test_mixed_time():
    with pytest.raises(ValueError): context([item(),item('ALT',time=item().open_time+timedelta(hours=4))])

def test_invalid_return():
    with pytest.raises(ValueError): context([item(ret=-100)])
