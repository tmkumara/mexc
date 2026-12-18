from datetime import datetime, timezone, timedelta
from decimal import Decimal as D
from types import SimpleNamespace
import pytest
from mexc_scanner.market_structure import structure

T=datetime(2026,1,1,tzinfo=timezone.utc)
def rows(values):
    return [SimpleNamespace(symbol='BTC_USDT',open_time=T+timedelta(hours=4*i),high=D(v)+1,low=D(v)-1,close=D(v),eligible_for_verification=lambda clock,delay: True) for i,v in enumerate(values)]
def run(r,**kw): return structure(r,r[-1].open_time+timedelta(hours=4,seconds=30),**kw)
def test_confirmation():
    r=rows([10,11,15,11,10]); assert not run(r[:-1])['swings']; assert run(r)['swings'][0]['confirmed_at']==r[-1].open_time

def test_equal_high(): assert not run(rows([10,15,15,11,10]))['swings']
def test_flat(): assert run(rows([10]*30))['trend']=='unknown'
def test_break_and_reversal():
    r=rows([10]*15+[12,15,12,10,11,17,18,19,18,17,9,8]); e=run(r)['events']; assert any(x['kind']=='initial_break' for x in e); assert any(x['kind']=='CHoCH' for x in e)
def test_prefix():
    r=rows([10]*15+[12,15,12,10,11,17,18,19,18,17,9,8]); full=run(r)
    for i in range(1,len(r)+1):
        p=run(r[:i]); assert p['events']==[x for x in full['events'] if x['time']<=r[i-1].open_time]; assert p['swings']==[x for x in full['swings'] if x['confirmed_at']<=r[i-1].open_time]
def test_gap():
    with pytest.raises(ValueError): run(rows([10,11,12])[::2])
def test_mixed():
    r=rows([10,11]); r[0].symbol='ALT'
    with pytest.raises(ValueError): run(r)
def test_policy():
    with pytest.raises(ValueError): run(rows([10]),wing=0)
def test_stale():
    with pytest.raises(ValueError): structure(rows([10]),T+timedelta(hours=8,seconds=30))
def test_unconfirmed():
    r=rows([10]); r[0].eligible_for_verification=lambda *a:False
    with pytest.raises(ValueError): run(r)
