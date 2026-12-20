from mexc_scanner.projections import project
from decimal import Decimal as D

def test_projection():
    r=dict(symbol='X',time=1,direction='bullish',score=70)
    p=project(r,D(100),D(2)); assert p['invalidation']==97 and p['target']==106
    assert p==project(r,D(100),D(2))
    r['direction']='bearish'; assert project(r,D(100),D(2))['target']==94
    r['score']=60; assert project(r,D(100),D(2)) is None
