from datetime import datetime, timezone, timedelta
from decimal import Decimal as D
from types import SimpleNamespace
import pytest
from mexc_scanner.exchange.models import Candle
from mexc_scanner.indicators import rsi_series, atr_series, zone, calculate, heatmap_point, breadth


@pytest.mark.parametrize('values,expected', [(range(1,16),100),(range(15,0,-1),0),([10]*15,50)])
def test_rsi_edges(values,expected):
    r = rsi_series(map(D,values))
    assert r[:14] == (None,)*14
    assert r[14] == expected


def test_wilder_reference():
    values = '44.34 44.09 44.15 43.61 44.33 44.83 45.10 45.42 45.84 46.08 45.89 46.03 45.61 46.28 46.28 46.00'.split()
    r = rsi_series(map(D,values))
    assert abs(r[14]-D('70.464135')) < D('0.000001')
    assert abs(r[15]-D('66.249619')) < D('0.000001')


@pytest.mark.parametrize('value,label', [(0,'oversold'),(30,'oversold'),(31,'weak_bearish'),(40,'weak_bearish'),(41,'neutral'),(59,'neutral'),(60,'strong_bullish'),(69,'strong_bullish'),(70,'overbought'),(100,'overbought')])
def test_zones(value,label):
    assert zone(D(value)) == label


def history():
    clock = datetime(2026,5,1,4,1,tzinfo=timezone.utc)
    rows = tuple(Candle(symbol='BTC_USDT',open_time=clock.replace(hour=0,minute=0)-timedelta(hours=4*i),open=D(100),high=D(102),low=D(98),close=D(100),volume_contracts=D(10)) for i in reversed(range(201)))
    return rows,clock


def test_atr_and_replay():
    rows,clock = history()
    a = atr_series(rows)
    assert a[:14] == (None,)*14 and a[14] == 4
    result = calculate(rows,clock)
    assert result == calculate(rows,clock)
    assert result.rsi == 50 and result.atr == 4 and result.atr_pct == 4
    assert result.relative_volume == 1 and result.rsi_change_24h == 0
    assert calculate(rows[:-1],clock-timedelta(hours=4)).rsi == result.previous_rsi
    assert breadth([result])['neutral'] == 1
    with pytest.raises(ValueError): breadth([result,result])
    d = SimpleNamespace(symbol=result.symbol,full=True,liquid=False,oi='1000')
    assert heatmap_point(result,d)['oi_usdt'] == '1000'
    d.oi = None
    assert heatmap_point(result,d) is None


@pytest.mark.parametrize('kind',['short','gap','stale','future','mixed'])
def test_invalid_history(kind):
    rows,clock = history()
    if kind == 'short': rows = rows[-199:]
    if kind == 'gap': rows = rows[:50]+rows[51:]
    if kind == 'stale': rows = rows[:-1]
    if kind == 'future': clock -= timedelta(hours=4)
    if kind == 'mixed': rows = rows[:-1]+(rows[-1].model_copy(update={'symbol':'ETH_USDT'}),)
    with pytest.raises(ValueError): calculate(rows,clock)
