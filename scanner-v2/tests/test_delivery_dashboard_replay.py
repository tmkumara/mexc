from decimal import Decimal as D
from types import SimpleNamespace as N
from mexc_scanner.backtest import outcome
from mexc_scanner.telegram_delivery import deliver
from mexc_scanner.dashboard import create_app
from fastapi.testclient import TestClient
from argon2 import PasswordHasher

def test_ambiguous_bar():
    p=dict(direction='bullish',invalidation=D(9),target=D(12))
    assert outcome(p,[N(low=D(8),high=D(13))])=='stop'
    assert outcome(p,[N(low=D(10),high=D(13))])=='target'
    assert outcome(p,[])=='unresolved'

def test_delivery(tmp_path):
    p=dict(id='a',symbol='X',direction='bullish',mode='research_only'); db=tmp_path/'d.db'; calls=[]
    assert deliver(db,p)=='disabled'
    def send(payload): calls.append(payload); return {'ok':True}
    args=dict(token='fake',chat_id='123',enabled=True,transport=send)
    assert deliver(db,p,**args)=='sent'
    assert deliver(db,p,**args)=='duplicate_or_pending' and len(calls)==1

def test_dashboard(tmp_path):
    (tmp_path/'task-0009-0012-summary.json').write_text('{"valid":1}')
    with TestClient(create_app(tmp_path,tmp_path/'auth.db',PasswordHasher().hash('test-password'))) as c:
        assert c.get('/api/snapshot/summary').status_code==401
        assert c.post('/login',json={'password':'wrong'}).status_code==401
        assert c.post('/login',json={'password':'test-password'}).status_code==200
        assert c.get('/api/snapshot/summary').json()=={'valid':1}
        assert c.get('/api/snapshot/secret').status_code==404
        assert c.post('/logout').status_code==200
        assert c.get('/api/snapshot/summary').status_code==401
