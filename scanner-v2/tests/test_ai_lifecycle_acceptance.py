import io, json, sqlite3
from contextlib import closing
from datetime import datetime, timezone
from urllib.error import HTTPError
import pytest
from mexc_scanner import ai_bridge as bridge
from mexc_scanner.runtime_scan import watched_signals

@pytest.fixture
def signal(tmp_path,monkeypatch):
    c=dict(id='x',symbol='BTC_USDT',direction='bullish',entry='100',stop='95',targets=['105','110','115'],liquidation_verified=False,trade_eligible=False)
    with closing(sqlite3.connect(tmp_path/'runtime.db')) as db, db:
        db.execute('CREATE TABLE signals(id TEXT PRIMARY KEY,payload TEXT,outcome TEXT)')
        db.execute('INSERT INTO signals VALUES(?,?,?)',('x',json.dumps(c),json.dumps({'state':'pending','targets_hit':0})))
    (tmp_path/'summary.json').write_text(json.dumps(dict(as_of=datetime.now(timezone.utc).isoformat(),new_signals=[c])))
    monkeypatch.setenv('MEXC_TELEGRAM_BOT_TOKEN','test-token'); monkeypatch.setenv('MEXC_TELEGRAM_CHAT_ID','test-chat')
    return c

def decide(p,decision):
    return bridge.review(p,dict(snapshot=bridge.snapshot(p)[0],signal_id='x',decision=decision,reason='test'))

def state(p):
    with closing(bridge.connect(p)) as db: return db.execute('SELECT state FROM reviews').fetchone()[0]

def test_approve_delivery(tmp_path,signal,monkeypatch):
    calls=[]
    def send(req,timeout):
        calls.append(json.loads(req.data)); return io.BytesIO(b'{"ok":true}')
    monkeypatch.setattr(bridge,'urlopen',send)
    assert decide(tmp_path,'APPROVE')=='queued'
    bridge.dispatch(tmp_path); bridge.dispatch(tmp_path)
    assert state(tmp_path)=='sent' and len(calls)==1
    assert 'Research only' in calls[0]['text']

def test_reject_invalidates(tmp_path,signal,monkeypatch):
    assert decide(tmp_path,'REJECT')=='invalidated'
    with closing(sqlite3.connect(tmp_path/'runtime.db')) as db:
        outcome=json.loads(db.execute('SELECT outcome FROM signals').fetchone()[0])
    assert outcome['state']=='invalidated' and outcome['reason']=='test'
    monkeypatch.setattr(bridge,'urlopen',lambda *a,**k: pytest.fail('unexpected delivery'))
    bridge.dispatch(tmp_path)
    with pytest.raises(ValueError): decide(tmp_path,'APPROVE')

def test_watch_reoffer(tmp_path,signal):
    assert decide(tmp_path,'WATCH')=='watching'
    ledger=[dict(signal=signal,outcome={'state':'pending'})]
    assert watched_signals(tmp_path,ledger,[])==[signal]
    assert watched_signals(tmp_path,ledger,[signal])==[]
    assert watched_signals(tmp_path,[dict(signal=signal,outcome={'state':'invalidated'})],[])==[]
    assert decide(tmp_path,'APPROVE')=='queued'
    assert watched_signals(tmp_path,ledger,[])==[]

def test_retry_rate_limit(tmp_path,signal,monkeypatch):
    assert decide(tmp_path,'APPROVE')=='queued'
    calls=[]
    def send(req,timeout):
        calls.append(1)
        if len(calls)==1: raise HTTPError(req.full_url,429,'limited',{},io.BytesIO(b'{"parameters":{"retry_after":60}}'))
        return io.BytesIO(b'{"ok":true}')
    monkeypatch.setattr(bridge,'urlopen',send)
    bridge.dispatch(tmp_path); assert state(tmp_path)=='retry_pending'
    bridge.dispatch(tmp_path); assert len(calls)==1
    with closing(bridge.connect(tmp_path)) as db, db: db.execute('UPDATE delivery_attempts SET next_at=0')
    bridge.dispatch(tmp_path); assert state(tmp_path)=='sent' and len(calls)==2

def test_unknown_no_retry(tmp_path,signal,monkeypatch):
    assert decide(tmp_path,'APPROVE')=='queued'
    def fail(*a,**k): raise TimeoutError()
    monkeypatch.setattr(bridge,'urlopen',fail)
    bridge.dispatch(tmp_path); assert state(tmp_path)=='delivery_unknown'
    monkeypatch.setattr(bridge,'urlopen',lambda *a,**k: pytest.fail('duplicate risk'))
    bridge.dispatch(tmp_path)

def test_delivery_persists_message_id(tmp_path, signal, monkeypatch):
    assert decide(tmp_path, 'APPROVE') == 'queued'
    monkeypatch.setattr(bridge, 'urlopen', lambda *a, **k: io.BytesIO(
        b'{"ok":true,"result":{"message_id":321}}'))
    bridge.dispatch(tmp_path)
    with closing(bridge.connect(tmp_path)) as db:
        attempts, last_attempt, sent, message_id = db.execute(
            'SELECT attempts,last_attempt_at,sent_at,telegram_message_id FROM delivery_attempts JOIN confirmed_delivery USING(id)'
        ).fetchone()
    assert attempts == 1 and message_id == 321 and sent >= last_attempt


def test_abandoned_legacy_claim_is_not_replayed(tmp_path, signal, monkeypatch):
    assert decide(tmp_path, 'APPROVE') == 'queued'
    with closing(bridge.connect(tmp_path)) as db, db:
        db.execute('CREATE TABLE delivery_attempts(id TEXT PRIMARY KEY, attempts INTEGER NOT NULL, next_at REAL NOT NULL)')
        db.execute("INSERT INTO delivery_attempts VALUES('x',1,0)")
        db.execute("UPDATE reviews SET state='sending'")
    monkeypatch.setattr(bridge, 'urlopen', lambda *a, **k: pytest.fail('duplicate risk'))
    bridge.dispatch(tmp_path)
    bridge.dispatch(tmp_path)
    assert state(tmp_path) == 'delivery_unknown'
    with closing(bridge.connect(tmp_path)) as db:
        assert db.execute('SELECT attempts,error_code FROM delivery_attempts JOIN confirmed_delivery USING(id)').fetchone() == (1, 'ABANDONED_SEND')

def test_concurrent_worker_does_not_duplicate_claim(tmp_path, signal, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    assert decide(tmp_path, 'APPROVE') == 'queued'
    entered, release = Event(), Event()
    calls = []

    def send(*args, **kwargs):
        calls.append(1)
        entered.set()
        assert release.wait(5)
        return io.BytesIO(b'{"ok":true,"result":{"message_id":42}}')

    monkeypatch.setattr(bridge, 'urlopen', send)
    with ThreadPoolExecutor(2) as workers:
        first = workers.submit(bridge.dispatch, tmp_path)
        try:
            assert entered.wait(5)
            workers.submit(bridge.dispatch, tmp_path).result(timeout=5)
            assert state(tmp_path) == 'sending'
        finally:
            release.set()
        first.result(timeout=5)
    assert calls == [1] and state(tmp_path) == 'sent'


def test_interrupted_after_transport_success_keeps_claim_ambiguous(tmp_path, signal, monkeypatch):
    assert decide(tmp_path, 'APPROVE') == 'queued'
    original_connect = bridge.connect

    class InterruptingConnection(sqlite3.Connection):
        def execute(self, sql, *args):
            if sql.startswith('UPDATE reviews SET state=?'):
                raise KeyboardInterrupt
            return super().execute(sql, *args)

    def interrupted_connect(directory):
        return sqlite3.connect(directory / 'ai-review.db', factory=InterruptingConnection)

    monkeypatch.setattr(bridge, 'connect', interrupted_connect)
    monkeypatch.setattr(bridge, 'urlopen', lambda *a, **k: io.BytesIO(
        b'{"ok":true,"result":{"message_id":123}}'))
    with pytest.raises(KeyboardInterrupt):
        bridge.dispatch(tmp_path)
    assert state(tmp_path) == 'sending'
    monkeypatch.setattr(bridge, 'connect', original_connect)
    with closing(original_connect(tmp_path)) as db, db:
        db.execute('UPDATE confirmed_delivery SET last_attempt_at=0')
    monkeypatch.setattr(bridge, 'urlopen', lambda *a, **k: pytest.fail('ambiguous send replayed'))
    bridge.dispatch(tmp_path)
    assert state(tmp_path) == 'delivery_unknown'
