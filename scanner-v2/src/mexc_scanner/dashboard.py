"""Loopback-only research snapshot dashboard, no trading controls."""
import csv, json, os, secrets, time, hashlib, sqlite3
from contextlib import closing
from pathlib import Path
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError

PREFIX='task-0009-0012-'
def create_app(directory=Path('output'), auth_db=Path('data/dashboard-auth.db'), password_hash=None):
    directory=Path(directory); auth_db=Path(auth_db); auth_db.parent.mkdir(parents=True,exist_ok=True)
    password_hash=password_hash or os.environ.get('MEXC_DASHBOARD_PASSWORD_HASH')
    if not password_hash: raise RuntimeError('Set MEXC_DASHBOARD_PASSWORD_HASH')
    with closing(sqlite3.connect(auth_db)) as db, db: db.execute('CREATE TABLE IF NOT EXISTS sessions (digest TEXT PRIMARY KEY, expires REAL NOT NULL)')
    app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
    def digest(t): return hashlib.sha256(t.encode()).hexdigest()
    def auth(req):
        with closing(sqlite3.connect(auth_db)) as db:
            row=db.execute('SELECT expires FROM sessions WHERE digest=?',(digest(req.cookies.get('session','')),)).fetchone()
        if not row or row[0]<=time.time(): raise HTTPException(401,'Authentication required')
    @app.middleware('http')
    async def headers(req, call_next):
        if req.headers.get('host','').split(':')[0] not in ('127.0.0.1','localhost','testserver'): return JSONResponse({'error':'Host denied'},403)
        response=await call_next(req); response.headers['Cache-Control']='no-store'; response.headers['X-Content-Type-Options']='nosniff'; response.headers['X-Frame-Options']='DENY'; response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self'"; return response
    attempts={}
    @app.post('/login')
    async def login(req:Request):
        if req.headers.get('origin') not in (None,'http://127.0.0.1:8765','http://localhost:8765'): raise HTTPException(403)
        key='local'; now=time.monotonic(); recent=[x for x in attempts.get(key,[]) if now-x<60]
        if len(recent)>=5: raise HTTPException(429)
        attempts[key]=recent+[now]
        body=await req.json(); password=body.get('password','')
        try: ok=isinstance(password,str) and len(password)<=1024 and PasswordHasher().verify(password_hash,password)
        except VerificationError: ok=False
        if not ok: raise HTTPException(401)
        attempts.clear(); token=secrets.token_urlsafe(32)
        with closing(sqlite3.connect(auth_db)) as db, db:
            db.execute('DELETE FROM sessions WHERE expires<=?',(time.time(),)); db.execute('INSERT INTO sessions VALUES (?,?)',(digest(token),time.time()+3600))
        response=JSONResponse({'ok':True}); response.set_cookie('session',token,httponly=True,samesite='strict',max_age=3600); return response
    @app.post('/logout')
    def logout(req:Request):
        auth(req)
        with closing(sqlite3.connect(auth_db)) as db, db: db.execute('DELETE FROM sessions WHERE digest=?',(digest(req.cookies['session']),))
        response=JSONResponse({'ok':True}); response.delete_cookie('session'); return response
    @app.get('/api/snapshot/{name}')
    def snapshot(name:str,req:Request):
        auth(req)
        if name=='pattern_charts':
            path=directory/'pattern-charts.json'
            if not path.exists(): raise HTTPException(503,'Run pattern chart refresh')
            return json.loads(path.read_text(encoding='utf-8'))
        if name=='analysis_stats':
            from .analysis_stats import report
            return report(directory)
        if name in ('signals','performance'):
            ledger=directory/'signal-history.json'
            if not ledger.exists(): raise HTTPException(503,'Run signal refresh first')
            records=json.loads(ledger.read_text(encoding='utf-8'))
            if name=='signals': return records
            from collections import Counter
            counts=Counter(r['status'] for r in records)
            resolved=counts['won']+counts['lost']
            return dict(counts, resolved_win_rate=round(100*counts['won']/resolved,2) if resolved else None)
        if name not in ('summary','patterns','ranking','projections','indicators','heatmap','exclusions'): raise HTTPException(404)
        suffix='csv' if name in ('indicators','heatmap','exclusions') else 'json'; p=directory/(PREFIX+name+'.'+suffix)
        if not p.is_file(): raise HTTPException(503,'Snapshot unavailable')
        with p.open(encoding='utf-8-sig',newline='') as f: return list(csv.DictReader(f)) if suffix=='csv' else json.load(f)
    @app.get('/',response_class=HTMLResponse)
    def index(): return Path(__file__).with_name('dashboard.html').read_text(encoding='utf-8')
    @app.get('/dashboard.js')
    def js():
        from fastapi.responses import Response
        return Response(Path(__file__).with_name('dashboard.js').read_text(encoding='utf-8'),media_type='application/javascript')
    @app.get('/dashboard.css')
    def css():
        from fastapi.responses import Response
        return Response(Path(__file__).with_name('dashboard.css').read_text(encoding='utf-8'),media_type='text/css')
    return app

def main():
    import uvicorn
    uvicorn.run(create_app(),host='127.0.0.1',port=8765)
if __name__=='__main__': main()
