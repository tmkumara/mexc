"""Offline paper-only cutover, real frozen screen and simulated private delivery."""
import asyncio
from contextlib import closing
from datetime import datetime as DT, timezone
import json
import os
import sqlite3
from threading import Thread
from http.server import ThreadingHTTPServer

import httpx
import pytest

from mexc_scanner import ai_bridge, pattern_report as worker, pending_delivery
from mexc_scanner import pattern_paper as p
from test_pattern_first import fixture, CLOCK, S, CLOSE

NOW = int(CLOCK.timestamp())
B = p.BAR
START = (NOW//B+1)*B


@pytest.fixture
def live(tmp_path, monkeypatch):
    class Frozen(DT):
        @classmethod
        def now(cls, tz=None):
            return CLOCK
    t = [NOW]
    monkeypatch.setattr(p, 'datetime', Frozen)
    monkeypatch.setattr(worker, 'datetime', Frozen)
    monkeypatch.setattr(p.time, 'time', lambda: t[0])
    monkeypatch.setattr(p.time, 'sleep', lambda n: None)
    monkeypatch.setenv("MEXC_TELEGRAM_BOT_TOKEN", "offline")
    monkeypatch.setenv("MEXC_TELEGRAM_CHAT_ID", "1234")
    (tmp_path/'summary.json').write_text(json.dumps(fixture()))
    return tmp_path, t


def start(live, short=False, send=True):
    path, t = live
    p.enable(path)
    (path/'summary.json').write_text(json.dumps(fixture(short)))
    assert p.register(path)['created'] == 1
    msgs = []
    if send:
        p.deliver(path, lambda m: (msgs.append(m) or 'sent', 0, len(msgs)))
        assert 'PAPER ONLY' in msgs[0] and 'WAIT_ENTRY' in msgs[0]
    return path, t, msgs


def bars(*ranges, short=False, offset=0):
    result = {}
    for i, pair in enumerate(ranges):
        if pair is None:
            continue
        low, high = pair
        if short:
            low, high = 200-high, 200-low
        at = START+(i+offset)*B
        result[at] = [at, str(high if short else low), str(high), str(low),
                      str(high if short else low), '5']
    return result


def candle(low, high, op, short=False):
    data = bars((low, high), short=short)[START]
    data[1] = str(200-op if short else op)
    return data


def get(path):
    with closing(p.connect(path)) as db:
        return dict(db.execute("SELECT * FROM paper").fetchone())


def feed(path, series, n=None):
    with closing(p.connect(path)) as db, db:
        stop = max(series) if n is None else START+n*B
        return p.advance(db, get(path)['id'], {k:[k,*v[1:]] for k,v in series.items()}, stop)


def tags(path):
    return [r['tag'] for r in p.status(path)['recent'][::-1]]


def test_real_scanner_pins_close_and_never_duplicates(live):
    path, _, msgs = start(live)
    data = json.loads((path/'summary.json').read_bytes())
    data['ranked'][0]['score'] += 1
    (path/'summary.json').write_text(json.dumps(data))
    assert p.register(path) == {'duplicate': True, 'created': 0}
    p.deliver(path, lambda *_: pytest.fail("duplicate"))
    assert p.status(path)['last_screen']['eligible'] == 1
    assert len(msgs) == 1 and tags(path) == ['WAIT_ENTRY']
    assert not (path/'runtime.db').exists() and not (path/'ai-review.db').exists()
    assert get(path)['start'] == START and get(path)['expires'] == START+96*B


def test_only_confirmed_unblocked_never_fallback(live):
    path, _ = live
    p.enable(path)
    s = fixture()
    s['coverage']['errors'] = {'X_USDT':'gap'}
    (path/'summary.json').write_text(json.dumps(s))
    assert p.register(path)['created'] == 0
    assert p.status(path)['last_screen']['global_blockers']
    assert not tags(path)


@pytest.mark.parametrize('short', [True,False])
@pytest.mark.parametrize('last,labels,outcome', [
    ((101,131),['TP1','TP2','TP3'],'TP1_FIRST'),
    ((94,103),['SL'],'SL_FIRST'),
    ((94,115),['AMBIGUOUS'],'AMBIGUOUS'),
])
def test_both_directions_result_restart(live,short,last,labels,outcome):
    path,t,msgs = start(live,short)
    first = candle(99,102,102,short)
    series = {START:first,START+B:candle(*last,102,short)}
    assert not feed(path, series)
    assert not feed(path, series)
    assert tags(path) == ['WAIT_ENTRY','ENTRY',*labels]
    assert get(path)['terminal'] and p.status(path)['outcomes'] == {outcome:1}
    t[0] = START+2*B+47
    p.deliver(path, lambda m:(msgs.append(m) or 'sent',0,len(msgs)))
    assert len(msgs) == len(labels)+2
    assert len({m.splitlines()[0] for m in msgs}) == 1
    assert all('PAPER ONLY' in m for m in msgs)
    assert all(r['delivery']=='sent' for r in p.status(path)['recent'])


@pytest.mark.parametrize('short', [True,False])
def test_tp1_then_tp2_then_sl_not_overwritten(live,short):
    path,_,_ = start(live,short)
    sequence = [(99,105,102),(101,111,102),(102,122,110),(94,120,113)]
    for i,(lo,hi,op) in enumerate(sequence):
        feed(path, {START+i*B:candle(lo,hi,op,short)})
    assert tags(path)==['WAIT_ENTRY','ENTRY','TP1','TP2','SL_AFTER_TP2']
    assert p.status(path)['targets_touched']==[1,1,0]
    assert p.status(path)['touched_stop']==1
    assert get(path)['outcome']=='TP1_FIRST' and get(path)['terminal']


@pytest.mark.parametrize('short', [False,True])
@pytest.mark.parametrize('spec,label', [
    ((99,115,102),'AMBIGUOUS_ENTRY'), ((94,103,102),'AMBIGUOUS_ENTRY'),
    ((99,101,99),'GAP_UNKNOWN'), ((108,112,109),'MISSED_BEFORE_ENTRY'),
    ((99,102,102),'ENTRY'), ((101,108,102),'WAIT_ENTRY')])
def test_closed_candle_entry_sequence(live,short,spec,label):
    path,_,_ = start(live,short)
    feed(path,{START:candle(*spec,short)})
    assert tags(path)[-1]==label
    assert get(path)['outcome'] not in ['TP1_FIRST','SL_FIRST']


@pytest.mark.parametrize('short', [True,False])
def test_open_at_entry_is_not_late_retest(live,short):
    path,_,_ = start(live,short)
    feed(path,{START:candle(99,111,100,short)})
    assert tags(path)==['WAIT_ENTRY','ENTRY','TP1']


def test_gap_checkpoints_never_skip_then_catchup(live):
    path,_,_=start(live)
    series = {START:candle(99,103,102), START+2*B:candle(100,131,103)}
    assert feed(path,series)==1
    assert tags(path)==['WAIT_ENTRY','ENTRY']
    assert get(path)['cursor']==START+B and p.status(path)['unresolved_data']==1
    series[START+B]=candle(94,102,101)
    assert feed(path,series)==0
    assert tags(path)==['WAIT_ENTRY','ENTRY','SL']
    assert p.status(path)['unresolved_data']==0


@pytest.mark.parametrize('method,wanted', [('missing','MISSING_HISTORY'),('waiting','NO_RETEST'),
                                            ('active','TIMEOUT'),('zero','UNKNOWN')])
def test_expiry_not_a_loss(live,method,wanted):
    path,_,_=start(live)
    history = bars(*([(101,102)]*96))
    if method=='missing':
        history.pop(START)
    elif method=='active':
        history[START]=candle(99,103,102)
    elif method=='zero':
        history[START][-1]='0'
    feed(path,history,96)
    assert tags(path)[-1]==wanted and p.status(path)['outcomes']=={wanted:1}


@pytest.mark.parametrize("mode",["late","unknown","absent","retry"])
def test_undelivered_registration_cannot_earn_a_win(live,mode):
    path,t,_=start(live,send=False)
    if mode=='late':
        def send(m):
            t[0]=START
            return 'sent',0,10
        p.deliver(path,send)
    elif mode=='unknown':
        p.deliver(path,lambda m:('delivery_unknown',0,None))
    elif mode=='retry':
        p.deliver(path,lambda m:('retry_pending',3600,None))
    t[0]=START+B*3
    p.deliver(path,lambda m:pytest.fail('stale replay'))
    feed(path,{START:candle(99,102,101),START+B:candle(99,133,102)})
    assert get(path)['outcome']=='UNANNOUNCED' and tags(path)==['WAIT_ENTRY']


def test_retry_claim_and_private_guard(live,monkeypatch):
    path,t,_=start(live,send=False)
    monkeypatch.setenv('MEXC_TELEGRAM_CHAT_ID','-10000')
    with pytest.raises(ValueError):
        p.deliver(path,lambda m:pytest.fail('public delivery'))
    monkeypatch.setenv('MEXC_TELEGRAM_CHAT_ID','4321')
    with pytest.raises(ValueError):
        p.deliver(path,lambda m:pytest.fail('wrong recipient'))
    monkeypatch.setenv('MEXC_TELEGRAM_CHAT_ID','1234')
    p.deliver(path,lambda m:('retry_pending',30,None))
    p.deliver(path,lambda m:pytest.fail('early replay'))
    t[0]+=30
    def send(m):
        p.deliver(path,lambda m:pytest.fail('concurrent send'))
        return 'sent',0,515
    p.deliver(path,send)
    assert p.status(path)['recent'][0]['message_id']==515


def wire(series):
    keys = ('time','open','high','low','close','vol')
    return {k:[v[i] for v in series] for i,k in enumerate(keys)}


def collision(kind,short=False,waiting=False):
    """One real 15M range, distinct 1M orderings, and a single open bar after the cutoff."""
    seq = [] if waiting else [candle(99,103,102,short)]
    t0 = START + len(seq)*B
    parent = candle(94,112,102,short)
    parent[0],parent[4],parent[5] = t0, str(98 if short else 102), '15'
    seq.append(parent)
    parts=[candle(101,103,102,short) for _ in range(15)]
    if waiting:
        parts[1]=candle(99,102,102,short)
    if kind=='SL':
        parts[3]=candle(94,103,102,short)
        parts[7]=candle(101,112,102,short)
    elif kind=='TP':
        parts[3]=candle(101,112,102,short)
        parts[7]=candle(94,103,102,short)
    elif kind=='PRE':
        parts[0]=candle(101,112,102,short)
        parts[6]=candle(94,103,102,short)
    else:
        parts[3]=candle(94,112,102,short)
    for n,b in enumerate(seq):
        b[0] = START+n*B
        b[4] = str(98 if short else 102)
    for n,b in enumerate(parts):
        b[0], b[5] = t0+n*60, "1"
        b[4] = str(98 if short else 102)
    return seq, parts


class Exchange:
    def __init__(self, rows, micro, *, clock=None):
        self.rows = rows
        self.micro = micro
        self.params=[]
        self.now = clock or (rows[-1][0]+B+p.pending.PUBLICATION_DELAY)
    async def get(self,path,params=None):
        if path.endswith("/ping"):
            return int(self.now*1000)
        assert path.endswith('/kline/'+S)
        self.params.append(params)
        if params['interval']=='Min15':
            return wire(self.rows)
        assert params['interval']=='Min1'
        if isinstance(self.micro, Exception):
            raise self.micro
        return wire(self.micro)


def replay_monitor(path,t,exchange):
    t[0] = exchange.now
    return asyncio.run(p.monitor(path,exchange))


@pytest.mark.parametrize('short',[True,False])
@pytest.mark.parametrize('waiting',[True,False])
@pytest.mark.parametrize('kind,labels,outcome', [
    ('SL',['SL'],'SL_FIRST'),('TP',['TP1','SL_AFTER_TP1'],'TP1_FIRST'),
    ('same',['AMBIGUOUS'],'AMBIGUOUS')])
def test_same_parent_real_fetch_and_child_sequence(live,short,waiting,kind,labels,outcome):
    path,t,notes=start(live,short)
    rows,children=collision(kind,short,waiting)
    start_ts=rows[-1][0]
    api=Exchange(rows,children[::-1])
    assert replay_monitor(path,t,api)==0
    assert tags(path)==['WAIT_ENTRY','ENTRY',*labels]
    assert get(path)['outcome']==outcome
    assert api.params[-1]=={'interval':'Min1','start':start_ts,'end':start_ts+B-1}
    assert len(api.params)==2
    status=p.status(path)
    assert status['minute_replays']=={'SAME_MINUTE' if kind=='same' else 'REPLAYED':1}
    assert status['recent'][0]['at_close']==start_ts+(8 if kind=='TP' else 4)*60
    assert replay_monitor(path,t,api)==0 and len(api.params)==2
    p.deliver(path,lambda m:(notes.append(m) or 'sent',0,len(notes)))
    assert "1M" in notes[-1] and labels[-1] in notes[-1]
    with closing(p.connect(path)) as db:
        evidence=json.loads(db.execute("SELECT evidence FROM replay").fetchone()[0])
        assert len(evidence['minutes'])==15 and evidence['parent'][0]==start_ts


@pytest.mark.parametrize('short',[True,False])
def test_no_award_of_target_before_entry(live,short):
    path,t,_=start(live,short)
    seq,micro=collision('PRE',short,True)
    replay_monitor(path,t,Exchange(seq,micro))
    assert tags(path)==['WAIT_ENTRY','MISSED_BEFORE_ENTRY']
    assert get(path)['highest']==0


@pytest.mark.parametrize('method',['missing','zero','negative','future','extra','clock','dupe',
                                   'bad_ohlc','low','high','units','opening','closing','timeout'])
def test_minute_integrity_and_unknown_not_a_win(live,method):
    path,t,_=start(live)
    series,rows=collision('TP')
    if method=='missing': rows.pop(9)
    elif method=='zero': rows[2][5]='0'
    elif method=='negative': rows[1][3]='-1'
    elif method=='future': rows[-1][0]+=60
    elif method=='extra': rows.append([rows[-1][0]+60,*rows[-1][1:]])
    elif method=='clock': rows[3][0]+=1
    elif method=='dupe': rows.append(rows[1])
    elif method=='bad_ohlc': rows[1][2]='95'
    elif method=='low': rows[7][3]='95'
    elif method=='high': rows[3][2]='111'
    elif method=='units': rows[-1][5]='6'
    elif method=='opening': rows[0][1]='101'
    elif method=='closing': rows[-1][4]='103'
    elif method=='timeout': rows=TimeoutError()
    replay_monitor(path,t,Exchange(series,rows))
    assert tags(path)==['WAIT_ENTRY','ENTRY','AMBIGUOUS']
    assert p.status(path)['outcomes']=={'AMBIGUOUS':1}
    assert p.status(path)['minute_replays']=={'DATA_UNVERIFIED':1}


@pytest.mark.parametrize('method',['forming','clean','skew','gap'])
def test_fetch_minute_only_for_known_complete_collision(live,method):
    path,t,_=start(live)
    rows,micro=collision('TP')
    if method=='clean':
        rows[1]=candle(101,111,105)
        rows[1][0]=START+B
    elif method=='gap':
        rows.pop(0)
    api=Exchange(rows,micro)
    if method=='forming':
        api.now-=1
    elif method=='skew':
        original=api.get
        async def wrong(endpoint,params=None):
            return 1000 if endpoint.endswith("/ping") else await original(endpoint,params)
        api.get=wrong
    got=replay_monitor(path,t,api)
    assert got==int(method in ('gap','skew'))
    assert all(query['interval']=='Min15' for query in api.params)
    assert tags(path)==dict(forming=['WAIT_ENTRY','ENTRY'],clean=['WAIT_ENTRY','ENTRY','TP1'],
                            skew=['WAIT_ENTRY'],gap=['WAIT_ENTRY'])[method]


def test_bridge_verified_read_and_legacy_gate(live,monkeypatch):
    path,t,notes=start(live)
    monkeypatch.setenv('MEXC_AI_READ_TOKEN','paper-read')
    with ThreadingHTTPServer(('127.0.0.1',0), ai_bridge.handler(path,'writer')) as srv:
        runner=Thread(target=srv.serve_forever,daemon=True)
        runner.start()
        try:
            with httpx.Client(base_url='http://127.0.0.1:%d'%srv.server_port,trust_env=False) as client:
                read={'Authorization':'Bearer paper-read'}
                assert client.get('/v1/pattern-paper').status_code==401
                status=client.get('/v1/pattern-paper',headers=read).json()
                assert status['open_count']==1 and status['orders'] is False
                assert client.get('/v1/market',headers=read).json()['pattern_paper']['mode']==p.VERSION
                for route in ('/v1/reviews','/v1/ai-signals','/v1/pending','/v1/pending/active'):
                    assert client.post(route,headers=read,json={}).status_code==401
                    assert client.post(route,headers={'Authorization':'Bearer writer'},json={}).status_code==409
        finally:
            srv.shutdown()
            runner.join()
    pending_delivery.dispatch(path,lambda m:pytest.fail('old writes'))
    ai_bridge.dispatch(path)
    assert not (path/'ai-review.db').exists()


def test_disable_never_creates_store(tmp_path, monkeypatch):
    assert p.status(tmp_path)=={'mode':'OFF'}
    assert not list(tmp_path.iterdir())
    for c in ('-10000','0','@public',''):
        monkeypatch.setenv('MEXC_TELEGRAM_CHAT_ID',c)
        with pytest.raises(ValueError):
            p.enable(tmp_path)
    assert not p.enabled(tmp_path)


def test_dont_hide_live_inflight_or_active(live):
    path,_=live
    with closing(p.pending.connect(path)) as db,db:
        db.execute("INSERT INTO reviews VALUES('a','b','{}','APPROVE','sending',0)")
    with pytest.raises(ValueError,match='outstanding'):
        p.enable(path)
    with closing(p.pending.connect(path)) as db,db:
        db.execute("UPDATE reviews SET state='sent'")
        db.execute("""INSERT INTO pending_setup(id,symbol,direction,spec,created,expires,state,checkpoint,updated)
                      VALUES('orig','TEST_USDT','bullish','{}',0,?,'PENDING',0,1)""",(NOW+2*B,))
    with pytest.raises(ValueError,match='active'):
        p.enable(path)
    assert not p.enabled(path)


def test_corrupt_marker_cannot_fall_back(live,monkeypatch):
    path,t=live
    (path/p.MARKER).write_text('')
    assert p.enabled(path)
    with pytest.raises(ValueError):
        ai_bridge.dispatch(path)


def test_monitor_dispatches_to_private_path_only(live,monkeypatch):
    path,t,notes=start(live)
    fake=Exchange(*collision('SL'))
    t[0]=fake.now
    class Client:
        def __init__(self, **kwargs):
            pass
        async def __aenter__(self):
            return fake
        async def __aexit__(self,*args):
            pass
    monkeypatch.setattr(p.pending,'MexcHttpClient',Client)
    assert asyncio.run(p.pending.run(path))==0
    assert get(path)['outcome']=='SL_FIRST'
    monkeypatch.setattr(pending_delivery,'send',lambda m:(notes.append(m) or 'sent',0,len(notes)))
    ai_bridge.dispatch(path)
    assert len(notes)==3 and all('PAPER ONLY' in note for note in notes)


@pytest.mark.parametrize("case",["off","absent","bad_marker","changed"])
def test_recipient_pin_is_required_before_old_code_can_release(live,monkeypatch,case):
    path,t=live
    if case=="off":
        assert not p.enabled(path)
        return
    p.enable(path)
    if case=="absent":
        (path/p.DATABASE).unlink()
    elif case=="bad_marker":
        (path/p.MARKER).write_text("")
    else:
        monkeypatch.setenv('MEXC_TELEGRAM_CHAT_ID','999')
    with pytest.raises(ValueError):
        p.enable(path)
    with pytest.raises(ValueError):
        ai_bridge.dispatch(path)
    assert p.enabled(path)


def test_same_minute_after_confirmed_entry_single_target_then_stop(live):
    path,t,_=start(live)
    bars15,micro=collision('TP')
    # The parent spans the retest, target and stop, but not a dual-touch minute.
    bars15.pop(0)
    bars15[0][0]=START
    for i,m in enumerate(micro):
        m[0]=START+i*60
    micro[2][3]='99'
    api=Exchange(bars15,micro)
    assert replay_monitor(path,t,api)==0
    result=p.status(path)
    assert result['first_touch_resolved']==1 and result['first_touch_total']==1
    assert result['tp1_first_fraction']==1 and result['touched_stop']==1
    assert result['outcomes']=={'TP1_FIRST':1}
    assert tags(path)==['WAIT_ENTRY','ENTRY','TP1','SL_AFTER_TP1']


def test_no_retest_before_final_minute_ambiguous_entry(live):
    path,t,_=start(live)
    rows,children=collision('same',False,True)
    children[1][3]='101'
    replay_monitor(path,t,Exchange(rows,children))
    assert tags(path)==['WAIT_ENTRY','AMBIGUOUS_ENTRY']
    assert p.status(path)['tp1_first_fraction'] is None
    assert p.status(path)['first_touch_total']==1


def test_irrecoverable_unknown_does_not_replay_sent_post(live):
    path,t,_=start(live,send=False)
    def crash(m):
        raise SystemExit(9)
    with pytest.raises(SystemExit):
        p.deliver(path,crash)
    t[0]+=121
    p.deliver(path,lambda m: pytest.fail("uncertain POST"))
    assert p.status(path)['delivery']=={'delivery_unknown':1}


def test_active_db_remains_preserved_on_repeated_activation(live):
    path,_,_=start(live)
    p.enable(path)
    assert p.status(path)['open_count']==1
    assert tags(path)==['WAIT_ENTRY']


def test_explicit_private_enable_legacy_delivery_guard(live):
    path,_=live
    with closing(p.pending.connect(path)) as db,db:
        db.execute("""INSERT INTO pending_setup(id,symbol,direction,spec,created,expires,state,checkpoint,updated)
                      VALUES('old','ABC_USDT','bullish','{}',0,?,'EXPIRED',0,1)""",(NOW-1,))
        db.execute("""INSERT INTO pending_outbox(setup_id,event,state) VALUES('old','e','sending')""")
    with pytest.raises(ValueError,match='delivery'):
        p.enable(path)
    assert not (path/p.MARKER).exists()
