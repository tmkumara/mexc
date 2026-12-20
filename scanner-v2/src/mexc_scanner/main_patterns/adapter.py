"""Research-only geometric patterns from main 460e720."""
import math
import pandas as pd
from .engine import detect, Params

def geometric(rows):
    if len(rows)<200: raise ValueError("insufficient history")
    if any(a.close_time != b.open_time for a,b in zip(rows,rows[1:])): raise ValueError("history gap")
    frame=pd.DataFrame([{k:float(getattr(r,k)) for k in ("high","low","close")} | {"volume":float(r.volume_contracts)} for r in rows],index=[r.open_time for r in rows])
    result=[]
    for m in detect(frame,prm=Params(pivot_scales=(3,5,8))):
        if m.status not in ("forming","broken_out"): continue
        if m.status=="broken_out" and m.breakout_idx!=len(rows)-1: continue
        if not all(v is not None and math.isfinite(v) and v>0 for v in (m.trigger_level,m.stop,m.target)): continue
        result.append(dict(symbol=rows[-1].symbol,pattern=m.kind,direction="bullish" if m.side=="long" else "bearish",status=m.status,score=float(m.score),trigger=m.trigger_level,stop=m.stop,target=m.target,pivots=[dict(time=rows[p.idx].open_time.isoformat(),price=p.price,kind=p.kind) for p in m.cand.pivots]))
    return result
