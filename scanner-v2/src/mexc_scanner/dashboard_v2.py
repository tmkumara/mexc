"""Single operator dashboard; no exchange order or AI review writes."""
import os, json, time, secrets, hashlib, hmac, sqlite3, re, threading
from pathlib import Path
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import SimpleCookie
from urllib.parse import urlsplit
from . import ai_bridge

STATE=Path(os.getenv('MEXC_DASHBOARD_STATE','/var/lib/mexc-scanner-v2'))
USER=os.getenv('MEXC_DASHBOARD_USER','operator')
HASH=os.getenv('MEXC_DASHBOARD_PASSWORD_HASH','')
SESSIONS={}; FAIL={}; LOCK=threading.Lock()

def password_ok(password):
    try:
        salt,digest=HASH.split(':'); actual=hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1).hex()
        return hmac.compare_digest(actual,digest)
    except (ValueError,TypeError): return False

def rows(db,sql):
    path=STATE/db
    if not path.is_file(): return None
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=2)) as c:
        c.row_factory=sqlite3.Row
        return [dict(r) for r in c.execute(sql)]

def data():
    s=json.loads((STATE/'summary.json').read_text(encoding='utf-8')); s.pop('dashboard_candles',None); s.pop('validation_volume_contracts',None); from datetime import datetime
    age=time.time()-datetime.fromisoformat(s['as_of']).timestamp()
    result={'summary':s,'age':age,'action_fresh':0<=age<=900,'errors':{}}
    for key,db,sql in [('signals','runtime.db','SELECT id,payload,outcome FROM signals LIMIT 1000'),('reviews','ai-review.db','SELECT id,decision,state,payload,created FROM reviews ORDER BY created DESC LIMIT 1000'),('journal','ai-review.db','SELECT payload FROM journal LIMIT 1000'),('delivery','ai-review.db','SELECT * FROM delivery_attempts LIMIT 1000')]:
        try:
            result[key]=rows(db,sql)
            for r in result[key] or []:
                for k in ('payload','outcome'):
                    if k in r:r[k]=json.loads(r[k])
        except (sqlite3.Error,ValueError) as e: result[key]=None; result['errors'][key]='Unavailable: '+type(e).__name__
    try:
        result['pending'] = rows('ai-review.db',
            """SELECT p.id,p.symbol,p.direction,p.state,p.expires,
                      CASE WHEN json_array_length(p.candles)>0 THEN p.checkpoint END AS checkpoint,
                      p.monitor_error,
                      p.signal_id,o.state AS delivery,o.message_id
               FROM pending_setup p LEFT JOIN pending_outbox o ON p.id=o.setup_id
               ORDER BY CASE WHEN p.state IN ('PENDING','MONITORING','CONFIRMATION_DETECTED',
                                               'AWAITING_AI_REVALIDATION') THEN 0 ELSE 1 END,
                        p.created DESC LIMIT 100""")
        monitor = rows('ai-review.db','SELECT observed,errors FROM pending_monitor_health WHERE id=1')
        result['pending_monitor'] = monitor[0] if monitor else None
    except sqlite3.Error:
        result['pending'] = None
        result['pending_monitor'] = None
    return result

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def send(self,status,body,kind='application/json',cookie=None):
        raw=body.encode() if isinstance(body,str) else json.dumps(body,allow_nan=False).encode()
        self.send_response(status); self.send_header('Content-Type',kind); self.send_header('Content-Length',str(len(raw))); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('X-Frame-Options','DENY'); self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        if cookie:self.send_header('Set-Cookie',cookie)
        self.end_headers(); self.wfile.write(raw)
    def session(self):
        try:
            c=SimpleCookie(self.headers.get('Cookie','')); key=c['mexc_dash'].value
            with LOCK:return key if SESSIONS.get(key,0)>time.time() else None
        except (KeyError,ValueError):return None
    def do_GET(self):
        path=urlsplit(self.path).path
        if path in ('/dashboard/','/dashboard/app.js','/dashboard/style.css'):
            name={'/dashboard/':'index.html','/dashboard/app.js':'app.js','/dashboard/style.css':'style.css'}[path]
            self.send(200,Path(__file__).with_name('dashboard_static').joinpath(name).read_text(),{'index.html':'text/html; charset=utf-8','app.js':'text/javascript','style.css':'text/css'}[name]);return
        if not self.session():self.send(401,{'error':'Login required'});return
        try:
            if path=='/dashboard/api/data':self.send(200,data())
            elif path=='/dashboard/api/chart':
                from urllib.parse import parse_qs
                symbol=parse_qs(urlsplit(self.path).query).get('symbol',['BTC_USDT'])[0]
                if not re.fullmatch(r'[A-Z0-9_]{1,40}',symbol):self.send(400,{'error':'Invalid symbol'});return
                s=json.loads((STATE/'summary.json').read_text(encoding='utf-8'))
                self.send(200,{'symbol':symbol,'as_of':s['as_of'],'candles':s.get('dashboard_candles',{}).get(symbol,[]),'patterns':s.get('geometric_patterns',{}).get(symbol,[])})
            else:self.send(404,{'error':'Not found'})
        except (OSError,ValueError,sqlite3.Error):self.send(503,{'error':'Data unavailable'})
    def do_POST(self):
        if self.headers.get('Origin')!=os.getenv('MEXC_DASHBOARD_ORIGIN','https://signal.buddieszone.lk') or self.headers.get('Content-Type')!='application/json':self.send(403,{'error':'Origin rejected'});return
        try:
            n=int(self.headers.get('Content-Length','0')); 
            if not 0<n<=8192: raise ValueError('Invalid length')
            b=json.loads(self.rfile.read(n))
            if not isinstance(b,dict): raise ValueError('Object required')
        except (ValueError,AssertionError):self.send(400,{'error':'Invalid request'});return
        if self.path=='/dashboard/api/login':
            with LOCK:
                now=time.time(); attempts=[t for t in FAIL.get('global',[]) if now-t<300]
                if len(attempts)>=8:self.send(429,{'error':'Try again in five minutes'});return
                FAIL['global']=attempts+[now]
                if not isinstance(b.get('password'),str) or len(b['password'])>256 or not password_ok(b['password']) or b.get('username')!=USER:self.send(401,{'error':'Invalid credentials'});return
                FAIL.clear(); SESSIONS.clear(); key=secrets.token_urlsafe(32); SESSIONS[key]=now+28800
            self.send(200,{'ok':True},cookie=f'mexc_dash={key}; Path=/dashboard/; HttpOnly; Secure; SameSite=Strict; Max-Age=28800');return
        key=self.session()
        if not key:self.send(401,{'error':'Login required'});return
        if self.path=='/dashboard/api/logout':
            with LOCK:SESSIONS.pop(key,None)
            self.send(200,{'ok':True},cookie='mexc_dash=; Path=/dashboard/; HttpOnly; Secure; SameSite=Strict; Max-Age=0');return
        if self.path=='/dashboard/api/journal':
            try:self.send(200,ai_bridge.journal(STATE,b))
            except (ValueError,KeyError,TypeError,ArithmeticError,sqlite3.Error):self.send(400,{'error':'Invalid or conflicting journal record'})
            return
        self.send(404,{'error':'Not found'})

if __name__=='__main__':
    if not HASH or not re.fullmatch(r'[0-9a-f]{32}:[0-9a-f]{128}',HASH):raise SystemExit('Configure password hash first')
    ThreadingHTTPServer(('127.0.0.1',8770),Handler).serve_forever()