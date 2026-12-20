from types import SimpleNamespace as N
from decimal import Decimal as D
from mexc_scanner.patterns import detect
import pytest

def test_patterns():
    rows=[N(symbol='X',open_time=i,open=D(10),close=D(10),high=D(11),low=D(9)) for i in range(20)]
    st=dict(symbol='X',open_time=19,swings=[],events=[])
    assert [p['pattern'] for p in detect(rows,st)]==['doji']
    with pytest.raises(ValueError): detect(rows[:-1],st)
