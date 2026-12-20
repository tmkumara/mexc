from types import SimpleNamespace as N
from mexc_scanner.ranking import rank

def test_rank():
    i=N(symbol='X',open_time=1,rsi=65,price_change_24h=2,relative_volume=2)
    s=dict(symbol='X',open_time=1,trend='bullish')
    p=[dict(direction='bullish')]*10
    assert rank(i,N(liquid=True),s,p,N(open_time=1,price_change_24h=0))['score']==100
    assert rank(i,N(liquid=False),s,p,N(open_time=1,price_change_24h=0)) is None
