"""Bounded read-only scanner runtime; research signals only."""
import asyncio, json, sqlite3, hashlib, os
from contextlib import closing
from datetime import datetime, timezone, timedelta
from decimal import Decimal as D
from pathlib import Path
from collections import Counter
from dataclasses import asdict
from .config.settings import load_settings
from .exchange.http_client import MexcHttpClient
from .exchange.contracts import parse_contract
from .exchange.tickers import fetch_ticker_snapshot
from .exchange.candles import parse_candles, eligible_candles
from .universe import Policy, evaluate
from .indicators import calculate
from .market_structure import structure
from .patterns import detect
from .ranking import rank
from .market_context import context
from .main_patterns.adapter import geometric
from .intelligence import collect, regime, alerts, review

def encode(x):
    return json.dumps(x, default=str, sort_keys=True, allow_nan=False)

def levels(r, rows, indicator):
    entry=rows[-1].close; sign=1 if r['direction']=='bullish' else -1
    risk=indicator.atr*D('1.5'); stop=entry-sign*risk
    targets=[entry+sign*risk*k for k in (1,2,3)]
    if min([stop,*targets])<=0 or risk<=0: return None
    pct=risk/entry*100
    return dict(id=hashlib.sha256(f"{r['symbol']}|{r['time']}|{r['direction']}".encode()).hexdigest(),symbol=r['symbol'],direction=r['direction'],signal_time=rows[-1].close_time.isoformat(),entry=str(entry),stop=str(stop),targets=list(map(str,targets)),rr=[1,2,3],stop_pct=str(pct),target_pct=[str(pct*k) for k in (1,2,3)],gross_roi_20x=[str(pct*k*20) for k in (1,2,3)],gross_stop_roi_20x=str(-pct*20),leverage=20,margin_mode='isolated',liquidation=None,leverage_warning='Unsuitable: stop distance >= 5%' if pct>=5 else 'Liquidation not verified; stop protection not guaranteed',score=r['score'],patterns=r['patterns'],rsi=str(indicator.rsi),relative_volume=str(indicator.relative_volume),status='research_only',trade_eligible=False,liquidation_verified=False)

def outcome(s, rows, now):
    start = datetime.fromisoformat(s.get('approved_at', s['signal_time']))
    expiry = start + timedelta(days=7)

    boundary = start.replace(hour=start.hour // 4 * 4, minute=0, second=0, microsecond=0)
    expected = boundary
    triggered_at = None
    hits = 0
    entry=D(s['entry']); stop=D(s['stop']); targets=list(map(D,s['targets'])); long=s['direction']=='bullish'
    def result(state):
        return dict(state=state,targets_hit=hits,triggered_at=triggered_at.isoformat() if triggered_at else None)
    for b in rows:
        if b.open_time < boundary: continue
        if b.close_time > now or b.open_time >= expiry: break
        if b.open_time!=expected: return result('missing_history')
        expected=b.close_time
        if b.open_time < start or b.close_time > expiry:
            if b.low <= entry <= b.high:
                return result('ambiguous')
            continue
        reached=sum(b.high>=t if long else b.low<=t for t in targets)
        stopped=b.low<=stop if long else b.high>=stop
        if triggered_at is None:
            if not b.low<=entry<=b.high: continue
            triggered_at=b.close_time; expiry=triggered_at+timedelta(days=7)
            if stopped or reached: return result('ambiguous')
            continue
        if stopped and reached>hits: return result('ambiguous')
        if stopped: return result('stop')
        hits=max(hits,reached)
        if hits==3: return result('target3')
    if now>=expiry and expected<expiry: return result('missing_history')
    return result(('expired_triggered' if triggered_at else 'expired_untriggered') if now>=expiry else ('triggered' if triggered_at else 'pending'))

def monthly(ledger):
    groups={}
    for x in ledger:
        month=datetime.fromisoformat(x['signal']['signal_time']).astimezone(timezone(timedelta(hours=5,minutes=30))).strftime('%Y-%m')
        groups.setdefault(month,[]).append(x['outcome'])
    result={}
    for month, items in groups.items():
        wins=sum(o['targets_hit']>=1 and o['state']!='ambiguous' for o in items)
        losses=sum(o['state']=='stop' and o['targets_hit']==0 for o in items)
        result[month]=dict(total=len(items),states=dict(Counter(o['state'] for o in items)),tp1_wins=wins,stop_before_tp1=losses,denominator=wins+losses,tp1_rate=wins/(wins+losses) if wins+losses else None)
    return result

def watched_signals(directory, ledger, new):
    review_db=directory/'ai-review.db'
    if not review_db.is_file(): return []
    with closing(sqlite3.connect(review_db,timeout=5)) as reviews:
        if not reviews.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reviews'").fetchone(): return []
        watched={i for (i,) in reviews.execute("SELECT id FROM reviews WHERE decision='WATCH'")}
    existing={n['id'] for n in new}
    return [x['signal'] for x in ledger if x['signal']['id'] in watched and x['outcome']['state'] in ('pending','triggered','missing_history') and x['signal']['id'] not in existing]

async def scan(config, directory):
    s=load_settings(config); u=s.universe; delay=s.market.close_verification_delay_seconds
    policy=Policy(D(u.turnover),D(u.oi),D(u.spread_pct),u.candles,u.age_seconds)
    directory.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(directory/'runtime.db',timeout=1)) as db:
        db.execute('CREATE TABLE IF NOT EXISTS signals(id TEXT PRIMARY KEY,payload TEXT NOT NULL,outcome TEXT NOT NULL)'); db.commit()
        db.execute('BEGIN IMMEDIATE') # exclusive writer reservation for whole scan
        async with MexcHttpClient(base_url='https://contract.mexc.com',timeout=s.market.request_timeout_seconds,requests_per_second=s.market.requests_per_second) as client:
            raw=await client.get('/api/v1/contract/detail'); contracts=[parse_contract(c) for c in raw if not c.get('isHidden',False)]
            snapshot=await fetch_ticker_snapshot(client); tickers={t.symbol:t for t in snapshot.tickers}
            clock=datetime.fromtimestamp((await client.get('/api/v1/contract/ping'))/1000,timezone.utc)
            decisions={c.symbol:evaluate(c,tickers.get(c.symbol),(),clock,overrides=u.overrides,policy=policy,delay=delay) for c in contracts}
            selected={k for k,v in decisions.items() if set(v.reasons)<= {'invalid_candle_history'}}
            old=[(i,json.loads(p),json.loads(o)) for i,p,o in db.execute('SELECT * FROM signals')]
            active=[(i,p,o) for i,p,o in old if o['state'] in ('pending','triggered','missing_history')]
            symbols=selected|{'BTC_USDT','ETH_USDT'}|{p['symbol'] for _,p,_ in active}; histories={}; errors={}; indicators={}; structures={}; patterns={}; geometric_patterns={}; geometric_errors={}
            for symbol in sorted(symbols):
                try:
                    data=await client.get(f'/api/v1/contract/kline/{symbol}',params={'interval':'Hour4','start':int(clock.timestamp())-250*14400,'end':int(clock.timestamp())})
                    rows=eligible_candles(parse_candles(symbol,data),clock,delay); histories[symbol]=rows
                    if symbol in selected or symbol in ('BTC_USDT','ETH_USDT'):
                        if len(rows)<u.candles: raise ValueError('insufficient completed candles')
                        indicators[symbol]=calculate(rows,clock,delay); structures[symbol]=structure(rows,clock,delay); patterns[symbol]=detect(rows,structures[symbol])
                        try: geometric_patterns[symbol]=geometric(rows)
                        except Exception as exc: geometric_errors[symbol]=str(exc)[:160]
                except Exception as exc: errors[symbol]=type(exc).__name__+': '+str(exc)[:160]; indicators.pop(symbol,None)
            if 'BTC_USDT' not in indicators: raise RuntimeError('BTC benchmark unavailable: '+encode(errors))
            ctx=context(indicators.values()); ranked=[]; new=[]
            frames, timeframe_errors=await collect(client,db,selected|{'BTC_USDT','ETH_USDT'},clock,delay)
            market_regime=regime(frames,selected,structures['BTC_USDT']['trend'])
            research_alerts=[a for symbol,i in indicators.items() for a in alerts(symbol,geometric_patterns.get(symbol,[]),i)]
            for symbol in sorted(selected & indicators.keys()):
                c=next(c for c in contracts if c.symbol==symbol); d=evaluate(c,tickers[symbol],histories[symbol],clock,overrides=u.overrides,policy=policy,delay=delay)
                i=indicators[symbol]
                if i.relative_volume is None: continue
                combined=patterns[symbol]+[p for p in geometric_patterns.get(symbol,[]) if p['status'] in ('confirmed','breakout','broken_out')]
                r=rank(i,d,structures[symbol],combined,indicators['BTC_USDT'])
                if not r: continue
                r['patterns']=[p['pattern'] for p in combined if p['direction']==r['direction']]; ranked.append(r)
            for key,p,o in active:
                if p['symbol'] in histories: db.execute('UPDATE signals SET outcome=? WHERE id=?',(encode(outcome(p,histories[p['symbol']],clock)),key))
            ledger=[dict(signal=json.loads(p),outcome=json.loads(o)) for p,o in db.execute('SELECT payload,outcome FROM signals')]
            risk_fields = ('symbol', 'contractSize', 'priceUnit', 'volUnit', 'minVol', 'maxVol',
                           'maxLeverage', 'maintenanceMarginRate', 'initialMarginRate', 'riskLimitType')
            risk = {}
            for contract in raw:
                symbol = contract.get('symbol')
                if symbol not in selected:
                    continue
                ticker = tickers.get(symbol)
                decision = decisions[symbol]
                risk[symbol] = {field: contract.get(field) for field in risk_fields}
                risk[symbol].update(
                    ticker_at_ms=ticker.timestamp_ms if ticker else None,
                    turnover_24h_usdt=ticker.turnover_24h if ticker else None,
                    open_interest_contracts=ticker.open_interest_contracts if ticker else None,
                    estimated_oi_usdt=decision.oi,
                    spread_pct=decision.spread_pct,
                    funding_rate=None,
                    contract_observed_at=clock.isoformat(),
                )
            result=dict(publication_delay_seconds=delay,validation_volume_contracts={k:[str(b.volume_contracts) for b in v[-250:]] for k,v in histories.items() if k in indicators},ai_eligible=sorted(selected & indicators.keys()),contract_risk=risk,dashboard_candles={k:[[b.open_time.isoformat(),str(b.open),str(b.high),str(b.low),str(b.close)] for b in v[-250:]] for k,v in histories.items() if k in indicators},dashboard_indicators={k:asdict(v) for k,v in indicators.items()},as_of=clock.isoformat(),status='partial',timeframes=frames,timeframe_errors=timeframe_errors,market_regime=market_regime,research_alerts=research_alerts,coverage=dict(contracts=len(contracts),classification=dict(Counter(d.classification for d in decisions.values())),liquidity_candidates=len(selected),analyzed=len(selected & indicators.keys()),ticker_rejected=len(snapshot.rejected),errors=errors),geometric_patterns=geometric_patterns,geometric_errors=geometric_errors,market=ctx,benchmarks={k:asdict(indicators[k]) for k in ('BTC_USDT','ETH_USDT') if k in indicators},ranked=sorted(ranked,key=lambda r:-r['score']),new_signals=new,monthly_research=monthly(ledger),ledger_counts=dict(Counter(x['outcome']['state'] for x in ledger)),limitations=['1H/1D incremental cache; 4H existing full fetch; weekly regime unavailable','classification provisional; review excluded','news and global metrics unavailable','manual trades and full monthly reports not implemented; monthly research counts provisional','research scores not probabilities','liquidation unavailable','confirmed geometry included in ranking; all alerts research-only; flags and cup/handle not implemented'])
            from . import code_review
            if code_review.enabled(directory):
                # Normalize timestamps and decimals exactly as readers will see them.
                result = json.loads(encode(result))
                code_review.publish(directory, result)
            db.commit()
        tmp=directory/'summary.tmp'; tmp.write_text(encode(result),encoding='utf-8'); os.replace(tmp,directory/'summary.json'); print(encode(result['coverage']))

def main():
    import argparse
    p=argparse.ArgumentParser(); p.add_argument('--config',default='config/default.yaml'); p.add_argument('--directory',type=Path,default=Path('data/runtime')); p.add_argument('command',choices=['scan-once','serve']); p.add_argument('--port',type=int,default=8766); a=p.parse_args()
    if a.command=='scan-once': asyncio.run(scan(a.config,a.directory))
    else:
        from http.server import BaseHTTPRequestHandler, HTTPServer
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path!='/summary': self.send_error(404); return
                try: body=(a.directory/'summary.json').read_bytes()
                except OSError: self.send_error(503); return
                self.send_response(200); self.send_header('Content-Type','application/json'); self.send_header('Cache-Control','no-store'); self.end_headers(); self.wfile.write(body)
        HTTPServer(('127.0.0.1',a.port),Handler).serve_forever()
if __name__=='__main__': main()
