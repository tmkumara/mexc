"""Authenticated research review bridge. No order execution."""
import argparse, hashlib, hmac, json, os, sqlite3, time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from decimal import Decimal
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def canonical(x):
    return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)


ACTION_MAX_AGE = 900
READ_MAX_AGE = 15300


def snapshot(directory, max_age=ACTION_MAX_AGE):
    raw=(directory/'summary.json').read_bytes()
    s=json.loads(raw)
    timestamp = datetime.fromisoformat(s['as_of'])
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise ValueError('snapshot timezone required')
    age=time.time()-timestamp.timestamp()
    if not 0<=age<=max_age: raise ValueError('stale snapshot')
    return hashlib.sha256(raw).hexdigest(),s



def read_snapshot(directory):
    digest, s = snapshot(directory, READ_MAX_AGE)
    age = time.time() - datetime.fromisoformat(s['as_of']).timestamp()
    if not 0 <= age <= READ_MAX_AGE:
        raise ValueError('stale snapshot')
    return s, {'snapshot': digest, 'as_of': s['as_of'],
               'age_seconds': round(age, 3),
               'freshness': 'fresh' if age <= ACTION_MAX_AGE else 'historical',
               'action_fresh': age <= ACTION_MAX_AGE,
               'read_max_age_seconds': READ_MAX_AGE}


def compact_candidates(s):
    # Keep complete signal records and all review identifiers. Omit raw geometry,
    # full timeframe series and other bulky diagnostics from the MCP projection.
    if 'signal_flow' in s:
        # The verifier reviews every code plan, not the clipped legacy AI shortlist.
        return dict(signal_flow=s['signal_flow'], new_signals=s['new_signals'],
                    screen_summary=s['screen_summary'],
                    counts={'new_signals':len(s['new_signals'])},
                    coverage=s['coverage'], market_regime=s['market_regime'],
                    limitations=s.get('limitations', []))
    alerts = sorted(s.get('research_alerts', []), key=lambda x: x.get('score', 0), reverse=True)
    ranked = sorted(s.get('ranked', []), key=lambda x: x.get('score', 0), reverse=True)
    symbols = {'BTC_USDT', 'ETH_USDT'} | {x['symbol'] for x in alerts[:20]+ranked[:20]+s.get('new_signals', []) if isinstance(x.get('symbol'), str)}
    return {'ai_eligible': s.get('ai_eligible', []), 'timeframes': {k:v for k,v in s.get('timeframes', {}).items() if k in symbols},
            'new_signals': s.get('new_signals', []),
            'research_alerts': alerts[:20], 'ranked': ranked[:20],
            'counts': {'new_signals': len(s.get('new_signals', [])),
                       'research_alerts': len(alerts), 'ranked': len(ranked)},
            'limitations': s.get('limitations', []),
            'market_regime': s.get('market_regime'), 'coverage': s.get('coverage')}


def gate(s, candidate):
    symbol=candidate['symbol']; direction=candidate['direction']
    return (s.get('market_regime',{}).get('regime')==direction
        and not s.get('coverage',{}).get('errors')
        and all(f in s.get('timeframes',{}).get(symbol,{}) for f in ('1H','1D'))
        and candidate.get('review',{}).get('status')=='AI_REVIEW_PENDING'
        and candidate.get('liquidation_verified') is True
        and candidate.get('trade_eligible') is True
        and Decimal(candidate['stop_pct'])<5)


def notification_integrity(candidate):
    try:
        entry, stop = (Decimal(str(candidate[k])) for k in ('entry','stop'))
        targets = [Decimal(str(x)) for x in candidate['targets']]
    except (KeyError, TypeError, ValueError, ArithmeticError) as exc:
        raise ValueError('missing or invalid levels') from exc
    if len(targets) != 3:
        raise ValueError('invalid target order')
    if not all(x.is_finite() and x>0 for x in [entry,stop,*targets]):
        raise ValueError('invalid price')
    if candidate['direction']=='bullish': valid=stop<entry<targets[0]<targets[1]<targets[2]
    elif candidate['direction']=='bearish': valid=stop>entry>targets[0]>targets[1]>targets[2]
    else: raise ValueError('invalid direction')
    if not valid: raise ValueError('invalid target order')


def connect(directory):
    directory.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(directory/'ai-review.db',timeout=5)
    db.executescript('''CREATE TABLE IF NOT EXISTS reviews(id TEXT PRIMARY KEY, snapshot TEXT, payload TEXT, decision TEXT, state TEXT, created REAL);
    CREATE TABLE IF NOT EXISTS journal(id TEXT PRIMARY KEY, payload TEXT NOT NULL);''')
    return db


def review(directory, body):
    from . import code_review
    code_only = code_review.enabled(directory)
    if code_only and set(body) != {'snapshot','signal_id','decision','reason'}:
        raise ValueError('review cannot author levels')
    digest,s=snapshot(directory)
    if code_only != (s.get('signal_flow') == code_review.FLOW):
        raise ValueError('new scan required')
    if body.get('snapshot')!=digest: raise ValueError('snapshot mismatch')
    candidate=next((c for c in s['new_signals'] if c['id']==body.get('signal_id')),None)
    if candidate is None: raise ValueError('unknown candidate')
    decision=body.get('decision'); reason=body.get('reason')
    if decision not in ('APPROVE','REJECT','WATCH') or not isinstance(reason,str) or not 1<=len(reason.strip())<=2000: raise ValueError('invalid decision')
    if decision=='APPROVE': notification_integrity(candidate)
    state={'APPROVE':'queued','REJECT':'invalidated','WATCH':'watching'}[decision]
    payload=canonical({'candidate':candidate,'reason':reason})
    with closing(connect(directory)) as db, db:
        runtime=directory/'runtime.db'
        if not runtime.is_file(): raise ValueError('runtime ledger missing')
        db.execute('ATTACH DATABASE ? AS runtime',(str(runtime),))
        db.execute('BEGIN IMMEDIATE')
        old=db.execute('SELECT snapshot,payload,decision,state FROM reviews WHERE id=?',(candidate['id'],)).fetchone()
        if old and old[:3]==(digest,payload,decision): return old[3]
        if old and old[2]!='WATCH': raise ValueError('immutable final review conflict')
        if old and code_only and json.loads(old[1])['candidate'] != candidate:
            raise ValueError('immutable watched plan conflict')
        if code_only:
            code_review.record(db, directory, digest, candidate, decision)
        else:
            row=db.execute('SELECT payload,outcome FROM runtime.signals WHERE id=?',(candidate['id'],)).fetchone()
            if row is None or json.loads(row[0])!=candidate: raise ValueError('runtime signal mismatch')
            outcome=json.loads(row[1])
            if outcome['state'] not in ('pending','triggered','missing_history'): raise ValueError('signal no longer active')
        db.execute('CREATE TABLE IF NOT EXISTS review_history(id TEXT,snapshot TEXT,payload TEXT,decision TEXT,created REAL)')
        db.execute('INSERT INTO review_history VALUES(?,?,?,?,?)',(candidate['id'],digest,payload,decision,time.time()))
        db.execute('INSERT OR REPLACE INTO reviews VALUES(?,?,?,?,?,?)',(candidate['id'],digest,payload,decision,state,time.time()))
        if not code_only and decision=='REJECT':
            outcome['state']='invalidated'; outcome['reason']=reason
            db.execute('UPDATE runtime.signals SET outcome=? WHERE id=?',(canonical(outcome),candidate['id']))
    return state


def journal(directory, body):
    # Closed manual trades only; amounts are user supplied, not exchange verified.
    required=('id','symbol','closed_at','gross_pnl','fees','funding')
    if any(k not in body for k in required): raise ValueError('missing journal fields')
    if not isinstance(body['id'],str) or not 1<=len(body['id'])<=100: raise ValueError('invalid id')
    dt=datetime.fromisoformat(body['closed_at']);
    if dt.tzinfo is None: raise ValueError('timezone required')
    gross,fees,funding=(Decimal(str(body[k])) for k in ('gross_pnl','fees','funding'))
    if not all(x.is_finite() for x in (gross,fees,funding)) or fees<0: raise ValueError('invalid amounts')
    row={k:body[k] for k in required}; row['net_pnl']=str(gross-fees+funding)
    with closing(connect(directory)) as db, db:
        db.execute('INSERT INTO journal VALUES(?,?)',(body['id'],canonical(row)))
    return row


def report(directory):
    from datetime import timedelta
    months={}
    with closing(connect(directory)) as db:
        for (raw,) in db.execute('SELECT payload FROM journal'):
            row=json.loads(raw); month=datetime.fromisoformat(row['closed_at']).astimezone(timezone(timedelta(hours=5,minutes=30))).strftime('%Y-%m')
            m=months.setdefault(month,{'count':0,'wins':0,'net_pnl':Decimal(0)})
            n=Decimal(row['net_pnl']); m['count']+=1; m['wins']+=int(n>0); m['net_pnl']+=n
        counts=dict(db.execute('SELECT state,count(*) FROM reviews GROUP BY state'))
    for m in months.values(): m['net_pnl']=str(m['net_pnl']); m['win_rate']=m['wins']/m['count']
    return {'manual_monthly':months,'review_counts':counts}


def signal_delivery(directory, signal_id):
    if len(signal_id) != 64 or any(char not in '0123456789abcdef' for char in signal_id):
        raise ValueError('invalid signal identity')
    with closing(connect(directory)) as db:
        row = db.execute('SELECT state FROM reviews WHERE id=?', (signal_id,)).fetchone()
        if row is None:
            return None
        tables = {item[0] for item in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        attempt = db.execute('SELECT attempts,next_at FROM delivery_attempts WHERE id=?', (signal_id,)).fetchone() if 'delivery_attempts' in tables else None
        details = db.execute('SELECT last_attempt_at,telegram_message_id,sent_at,error_code FROM confirmed_delivery WHERE id=?', (signal_id,)).fetchone() if 'confirmed_delivery' in tables else None
        fields = ('attempts', 'next_at', 'last_attempt_at', 'telegram_message_id', 'sent_at', 'error_code')
        delivery = dict(zip(fields, (*(attempt or (None, None)), *(details or (None,) * 4))))
        if row[0] != 'retry_pending':
            delivery['next_at'] = None
        return dict(id=signal_id, state=row[0], **delivery)


def dispatch(directory):
    from . import pattern_paper, code_review
    code_only = code_review.enabled(directory)
    if code_only:
        pinned, title = code_review.binding(directory)
    elif pattern_paper.enabled(directory):
        return pattern_paper.deliver(directory)
    # Retry only explicit Telegram rate-limit refusals; ambiguous sends are not replayed.
    token=os.environ['MEXC_TELEGRAM_BOT_TOKEN']; chat=os.environ['MEXC_TELEGRAM_CHAT_ID']
    with closing(connect(directory)) as db:
        with db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('CREATE TABLE IF NOT EXISTS delivery_attempts(id TEXT PRIMARY KEY, attempts INTEGER NOT NULL, next_at REAL NOT NULL)')
            db.execute('''CREATE TABLE IF NOT EXISTS confirmed_delivery(
                          id TEXT PRIMARY KEY, last_attempt_at REAL, telegram_message_id INTEGER,
                          sent_at REAL, error_code TEXT)''')
            # A process could be interrupted after Telegram accepts a message.
            # Abandoned claims move to unknown and are never replayed.
            cutoff = time.time() - 120
            abandoned = db.execute('''SELECT reviews.id FROM reviews LEFT JOIN delivery_attempts a
                                      ON a.id=reviews.id LEFT JOIN confirmed_delivery d ON d.id=reviews.id
                                      WHERE reviews.state='sending'
                                      AND COALESCE(d.last_attempt_at,a.next_at,0)<=?''', (cutoff,)).fetchall()
            db.executemany("UPDATE reviews SET state='delivery_unknown' WHERE id=?", abandoned)
            db.executemany('''INSERT INTO confirmed_delivery(id,error_code) VALUES(?,'ABANDONED_SEND')
                              ON CONFLICT(id) DO UPDATE SET error_code=excluded.error_code''', abandoned)
        rows = db.execute("SELECT id,payload,created,snapshot,decision FROM reviews WHERE state IN ('queued','retry_pending')").fetchall()
        if code_only and rows and (chat != pinned or code_review.verify_group(title) != pinned):
            raise ValueError("review destination changed")
        for key, raw, created, digest, decision in rows:
            c = json.loads(raw)['candidate']
            if not code_only:
                notification_integrity(c)
            with db:
                db.execute('BEGIN IMMEDIATE')
                now = time.time()
                if code_only:
                    if not code_review.deliverable(directory, key, c, digest, decision):
                        db.execute("UPDATE reviews SET state='expired' WHERE id=? AND state IN ('queued','retry_pending')", (key,))
                        continue
                elif c.get('source') == code_review.FLOW:
                    raise ValueError("review-only marker missing")
                if not 0 <= now - created <= ACTION_MAX_AGE:
                    db.execute("UPDATE reviews SET state='expired' WHERE id=? AND state IN ('queued','retry_pending')", (key,))
                    continue
                attempt = db.execute('SELECT attempts,next_at FROM delivery_attempts WHERE id=?', (key,)).fetchone()
                if attempt and attempt[1] > now:
                    continue
                claimed = db.execute("UPDATE reviews SET state='sending' WHERE id=? AND state IN ('queued','retry_pending')", (key,)).rowcount
                if not claimed:
                    continue
                count = (attempt[0] if attempt else 0) + 1
                db.execute('''INSERT INTO delivery_attempts(id,attempts,next_at)
                              VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET
                              attempts=excluded.attempts,next_at=excluded.next_at''', (key,count,now))
                db.execute('''INSERT INTO confirmed_delivery(id,last_attempt_at) VALUES(?,?)
                              ON CONFLICT(id) DO UPDATE SET last_attempt_at=excluded.last_attempt_at,
                              error_code=NULL''', (key,now))
            state, delay, error, message_id = 'delivery_unknown', 0, 'AMBIGUOUS_SEND', None
            try:
                message=(f"AI-approved research alert {c['symbol']} {c['direction']}\nEntry {c['entry']} | SL {c['stop']} | TP {c['targets']}\nID {key}\nLiquidation verified: {c.get('liquidation_verified',False)}. Research only; not an order.")
                if code_only:
                    message = code_review.format_alert(c)
                elif c.get('source')=='chatgpt_ai':
                    from .telegram_format import format_signal
                    message = format_signal(c)
                req=Request('https://api.telegram.org/bot'+token+'/sendMessage',data=canonical({'chat_id':chat,'text':message}).encode(),headers={'Content-Type':'application/json'})
                with urlopen(req,timeout=15) as response: result=json.load(response)
                if code_only and ((result.get('result') or {}).get('chat', {}).get('id') != int(chat)
                                  or type((result.get('result') or {}).get('message_id')) is not int):
                    raise ValueError('unverified Telegram response')
                if result.get('ok') is True:
                    state, error = 'sent', None
                    returned = (result.get('result') or {}).get('message_id')
                    if type(returned) is int:
                        message_id = returned
            except HTTPError as exc:
                if exc.code==429:
                    try: delay=max(1,int(json.load(exc).get('parameters',{}).get('retry_after',60)))
                    except (ValueError,TypeError,OSError): delay=60
                    state = 'retry_pending' if count < 5 else 'delivery_failed'
                    error = 'TELEGRAM_RATE_LIMIT'
                elif exc.code in (400,401,403,404):
                    state, error = 'delivery_failed', 'TELEGRAM_REFUSED'
            except Exception: pass
            with db:
                updated = db.execute("UPDATE reviews SET state=? WHERE id=? AND state IN ('sending','delivery_unknown')", (state,key)).rowcount
                if updated:
                    finished = time.time()
                    db.execute('UPDATE delivery_attempts SET next_at=? WHERE id=?',
                               (finished + delay if state == 'retry_pending' else 0, key))
                    db.execute('''UPDATE confirmed_delivery SET telegram_message_id=?,
                                  sent_at=?,error_code=? WHERE id=?''',
                               (message_id, finished if state == 'sent' else None, error, key))


ERROR_CODES = {
    'direct Telegram requires three targets': 'DIRECT_TARGETS_REQUIRED',
    'stop inside structural invalidation': 'DIRECT_STOP_INVALID',
    'confirmation cannot close in entry zone': 'DIRECT_RULE_OUTSIDE_ZONE',
    'direct Telegram requires V2.3 candle evidence': 'DIRECT_EVIDENCE_REQUIRED',
    'direct Telegram requires verified tick': 'DIRECT_TICK_REQUIRED',
    'stale snapshot': 'STALE_SNAPSHOT',
    'snapshot mismatch': 'SNAPSHOT_MISMATCH',
    'snapshot changed': 'SNAPSHOT_MISMATCH',
    'symbol not eligible': 'SYMBOL_NOT_ELIGIBLE',
    'invalid price': 'INVALID_PRICE',
    'latest candle missing': 'LATEST_CANDLE_MISSING',
    'insufficient history': 'INSUFFICIENT_HISTORY',
    'candle continuity error': 'CANDLE_CONTINUITY_ERROR',
    'duplicate setup': 'DUPLICATE_SETUP',
    'invalid tick alignment': 'INVALID_TICK_ALIGNMENT',
    'invalid target order': 'INVALID_TARGET_ORDER',
    'invalid direction': 'INVALID_DIRECTION',
    'immutable AI plan conflict': 'IMMUTABLE_PLAN_CONFLICT',
}


def application_error(exc, fallback):
    return {'error': fallback, 'code': ERROR_CODES.get(str(exc), fallback)}



def handler(directory, token):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def reply(self,status,body):
            raw=canonical(body).encode(); self.send_response(status); self.send_header('Content-Type','application/json'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(raw))); self.end_headers(); self.wfile.write(raw)
        def authorized(self):
            expected = os.environ.get('MEXC_AI_READ_TOKEN', token) if self.command=='GET' else token
            if not hmac.compare_digest(self.headers.get('Authorization','').encode(),('Bearer '+expected).encode()): self.reply(401,{'error':'unauthorized'}); return False
            return True
        def do_GET(self):
            if not self.authorized(): return
            try:
                if self.path=='/health': self.reply(200,{'status':'ok'})
                elif self.path=='/v1/market':
                    from .pattern_paper import enabled, status
                    s,meta=read_snapshot(directory)
                    if enabled(directory):
                        meta['pattern_paper'] = status(directory)
                    self.reply(200,{**meta,'market_regime':s.get('market_regime'),'coverage':s.get('coverage'),'benchmarks':{k:v for k,v in s.get('timeframes',{}).items() if k in ('BTC_USDT','ETH_USDT')}})
                elif self.path=='/v1/pattern-paper':
                    from .pattern_paper import status
                    self.reply(200, status(directory, limit=50))
                elif self.path=='/v1/candidates':
                    s,meta=read_snapshot(directory); self.reply(200,{**meta,'summary':s})
                elif self.path=='/v1/candidates/compact':
                    s,meta=read_snapshot(directory); self.reply(200,{**meta,'summary':compact_candidates(s)})
                elif self.path.startswith('/v1/symbol/'):
                    from .ai_first import symbol_context
                    self.reply(200,symbol_context(directory,self.path.rsplit('/',1)[1]))
                elif self.path.startswith('/v1/risk/'):
                    from .ai_first import contract_risk
                    self.reply(200,contract_risk(directory,self.path.rsplit('/',1)[1]))
                elif self.path in ('/v1/overview', '/v2.3/overview'):
                    from .batch_context import overview
                    self.reply(200,overview(directory, compact=self.path == '/v2.3/overview'))
                elif self.path.startswith('/v1/pattern-shadow/'):
                    from .pattern_report import page
                    _, _, _, digest, offset = self.path.split('/')
                    self.reply(200, page(directory, digest, int(offset)))
                elif self.path.startswith('/v1/batch/'):
                    from .batch_context import batch
                    _,_,_,digest,symbols=self.path.split('/')
                    self.reply(200,batch(directory,symbols.split(','),digest))
                elif self.path=='/v1/pending' or self.path.startswith('/v1/pending?'):
                    from urllib.parse import parse_qs, urlsplit
                    from .pending_revalidation import list_setups
                    query = parse_qs(urlsplit(self.path).query, max_num_fields=3, strict_parsing=True)
                    if set(query) - {'state', 'limit', 'offset'} or any(len(v) != 1 for v in query.values()):
                        raise ValueError('invalid pending filter')
                    self.reply(200, list_setups(directory, query.get('state',['active'])[0],
                                               int(query.get('limit',['20'])[0]),
                                               int(query.get('offset',['0'])[0])))
                elif self.path.startswith('/v1/pending/'):
                    from .pending_revalidation import context
                    self.reply(200, context(directory, self.path.removeprefix('/v1/pending/')))
                elif self.path.startswith('/v1/signal-delivery/'):
                    delivery = signal_delivery(directory, self.path.removeprefix('/v1/signal-delivery/'))
                    self.reply(200, delivery) if delivery else self.reply(404, {'code': 'SIGNAL_NOT_FOUND'})
                elif self.path=='/v1/report': self.reply(200,report(directory))
                else: self.reply(404,{'error':'not found'})
            except ValueError as exc:
                code = ERROR_CODES.get(str(exc))
                status = {'SNAPSHOT_MISMATCH': 409, 'SYMBOL_NOT_ELIGIBLE': 400}.get(code, 503)
                self.reply(status, application_error(exc, 'DATA_UNAVAILABLE'))
            except (OSError,sqlite3.Error): self.reply(503,{'error':'data unavailable','code':'DATA_UNAVAILABLE'})
        def do_POST(self):
            if not self.authorized(): return
            try:
                from . import code_review
                if code_review.enabled(directory) and self.path not in ('/v1/journal','/v1/reviews'):
                    self.close_connection = True
                    self.reply(409, {'error': 'scanner-authored plans only', 'code': 'REVIEW_ONLY'})
                    return
                from .pattern_paper import enabled
                if enabled(directory) and self.path != '/v1/journal':
                    self.close_connection = True
                    self.reply(409, {'error': 'private test: signal writes disabled', 'code': 'PAPER_ONLY'})
                    return
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=16384: raise ValueError('invalid length')
                body=json.loads(self.rfile.read(n))
                if not isinstance(body,dict): raise ValueError('object required')
                if self.path=='/v1/reviews': self.reply(200,{'state':review(directory,body)})
                elif self.path=='/v1/ai-signals':
                    from .ai_first import submit
                    self.reply(200,submit(directory,body))
                elif self.path=='/v1/pending':
                    from .pending_setups import submit
                    self.reply(200, submit(directory, body))
                elif self.path.startswith('/v1/pending/'):
                    from .pending_revalidation import resolve
                    self.reply(200, resolve(directory, self.path.removeprefix('/v1/pending/'), body))
                elif self.path=='/v1/journal': self.reply(200,journal(directory,body))
                else: self.reply(404,{'error':'not found'})
            except (ValueError,KeyError,TypeError,ArithmeticError,sqlite3.IntegrityError) as exc:
                self.reply(400, application_error(exc, 'INVALID_REQUEST'))
            except (OSError,sqlite3.Error): self.reply(503,{'error':'data unavailable'})
    return Handler


def main():
    p=argparse.ArgumentParser(); p.add_argument('command',choices=['serve','dispatch','report']); p.add_argument('--directory',type=Path,default=Path('data/runtime')); p.add_argument('--port',type=int,default=8767); a=p.parse_args()
    if a.command=='report': print(canonical(report(a.directory)))
    elif a.command=='dispatch':
        dispatch(a.directory)
        from . import pattern_paper
        from . import code_review
        if not pattern_paper.enabled(a.directory) and not code_review.enabled(a.directory):
            from .pending_delivery import dispatch as dispatch_pending
            dispatch_pending(a.directory)
    else:
        token=os.environ.get('MEXC_AI_REVIEW_TOKEN','')
        if len(token)<32: raise SystemExit('MEXC_AI_REVIEW_TOKEN must contain at least 32 characters')
        ThreadingHTTPServer(('127.0.0.1',a.port),handler(a.directory,token)).serve_forever()

if __name__=='__main__': main()
