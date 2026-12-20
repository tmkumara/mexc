"""Read-only release audit and local research dashboard; no trading or delivery."""
import argparse, json, sqlite3, html
from pathlib import Path
from decimal import Decimal
from contextlib import closing
from http.server import BaseHTTPRequestHandler, HTTPServer
from .ai_bridge import canonical


def risk(candidate):
    try:
        e,s=map(lambda x: Decimal(str(x)), (candidate['entry'],candidate['stop']))
        t=[Decimal(str(x)) for x in candidate['targets']]
        direction=candidate['direction']
        if direction not in ('bullish','bearish') or len(t)!=3 or not all(x.is_finite() and x>0 for x in [e,s,*t]): raise ValueError()
        sign=1 if direction=='bullish' else -1
        distance=sign*(e-s)
        if distance<=0 or not 0<sign*(t[0]-e)<sign*(t[1]-e)<sign*(t[2]-e): raise ValueError()
        pct=100*distance/e
        return {'valid_levels':True,'stop_pct':str(pct),'rr':[str(sign*(x-e)/distance) for x in t], 'eligible':False,'reason':'20x stop >= 5%' if pct>=5 else 'Actual liquidation and position tier not verified'}
    except (KeyError,ValueError,TypeError,ArithmeticError):
        return {'valid_levels':False,'eligible':False,'reason':'Invalid levels'}


def audit(directory):
    s=json.loads((directory/'summary.json').read_text(encoding='utf-8'))
    databases={}
    for name in ('runtime.db','ai-review.db'):
        p=directory/name
        if not p.is_file(): databases[name]={'integrity':'missing'}; continue
        with closing(sqlite3.connect(p.resolve().as_uri()+'?mode=ro',uri=True)) as db:
            tables=[r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
            databases[name]={'integrity':db.execute('PRAGMA integrity_check').fetchone()[0],'counts':{t:db.execute('SELECT count(*) FROM "'+t.replace('"','""')+'"').fetchone()[0] for t in tables}}
    return {'as_of':s['as_of'],'coverage':s['coverage'],'regime':s.get('market_regime'),'research_monthly':s.get('monthly_research',{}),'databases':databases,'candidates':[{'symbol':c['symbol'],'id':c['id'],**risk(c)} for c in s['new_signals']], 'production_ready':False,'blockers':['Actual liquidation verification','Live authenticated AI callback','Telegram delivery acceptance','Historical walk-forward backtest','Linux deployment acceptance']}


def page(result):
    return '<!doctype html><meta charset="utf-8"><title>MEXC release audit</title><h1>Research readiness — not production approved</h1><pre>'+html.escape(json.dumps(result,indent=2))+'</pre>'


def main():
    p=argparse.ArgumentParser(); p.add_argument('command',choices=['audit','serve']); p.add_argument('--directory',type=Path,required=True); a=p.parse_args()
    if a.command=='audit':
        result=audit(a.directory); print(canonical(result));
        if any(x['integrity']!='ok' for x in result['databases'].values()): raise SystemExit(1)
    else:
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path!='/': self.send_error(404); return
                try: raw=page(audit(a.directory)).encode()
                except Exception: self.send_error(503); return
                self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Security-Policy',"default-src 'none'"); self.send_header('Content-Length',str(len(raw))); self.end_headers(); self.wfile.write(raw)
        HTTPServer(('127.0.0.1',8768),Handler).serve_forever()
if __name__=='__main__': main()
