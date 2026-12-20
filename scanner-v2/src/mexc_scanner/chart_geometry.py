"""Confirmed 4h geometric patterns; heuristic research rules, not probabilities."""
from datetime import timedelta

def geometry(rows, st):
    b=rows[-1]; a=rows[-2]; t=b.open_time
    index={r.open_time:i for i,r in enumerate(rows)}; n=len(rows)-1
    piv=[(index[p['pivot_time']],float(p['price']),p['side']) for p in st['swings'] if p['pivot_time'] in index and p['confirmed_at']<t and index[p['pivot_time']]>=n-60]
    piv.sort(); clean=[]
    for p in piv:
        if clean and p[0]==clean[-1][0]: continue
        if clean and p[2]==clean[-1][2]:
            if (p[1]>clean[-1][1])==(p[2]=='high'): clean[-1]=p
        else: clean.append(p)
    out=[]; close=float(b.close); prev=float(a.close); tol=close*.002
    def point(i,v): return dict(time=rows[i].open_time,price=v)
    def emit(name,d,ps,lines,context='unclassified'):
        out.append(dict(symbol=b.symbol,time=t,pattern=name,direction=d,context=context,anchors=[point(i,v) for i,v,_ in ps],lines=[[point(i,v),point(j,w)] for i,v,j,w in lines],geometry_version=1))
    def crossed(v,w,d): return prev<=v and close>w+tol if d=='bullish' else prev>=v and close<w-tol
    def line(p,q,i): return p[1]+(q[1]-p[1])*(i-p[0])/(q[0]-p[0])
    for side,d,name,hs in [('high','bearish','double_top','head_and_shoulders'),('low','bullish','double_bottom','inverse_head_and_shoulders')]:
        for k,label in [(3,name),(5,hs)]:
            ps=clean[-k:]
            if len(ps)!=k or ps[0][2]!=side or ps[-1][2]!=side: continue
            if n-ps[-1][0]>16: continue
            left,right=ps[0],ps[-1]; scale=(left[1]+right[1])/2
            if abs(left[1]-right[1])>scale*.025: continue
            neck=ps[1]; q=ps[-2]
            v=neck[1] if k==3 else line(neck,q,n); w=neck[1] if k==3 else line(neck,q,n-1)
            if abs(scale-v)<scale*.025: continue
            if k==5 and not ((ps[2][1]>max(left[1],right[1])+scale*.015) if side=='high' else (ps[2][1]<min(left[1],right[1])-scale*.015)): continue
            if crossed(w,v,d): emit(label,d,ps,[(neck[0],neck[1],n,v)],'reversal')
    ps=clean[-6:]; highs=[p for p in ps if p[2]=='high']; lows=[p for p in ps if p[2]=='low']
    if len(highs)<3 or len(lows)<3 or n-ps[-1][0]>12: return out
    u,z=highs[0],highs[-1]; l,q=lows[0],lows[-1]; start=max(u[0],l[0]); width=line(u,z,start)-line(l,q,start); end=line(u,z,n)-line(l,q,n)
    if width<=close*.015 or end<=0: return out
    if any(abs(p[1]-line(u,z,p[0]))>width*.15 for p in highs) or any(abs(p[1]-line(l,q,p[0]))>width*.15 for p in lows): return out
    us=(z[1]-u[1])/(z[0]-u[0]); ls=(q[1]-l[1])/(q[0]-l[0]); flat=width*.15/max(1,n-start)
    up=crossed(line(u,z,n-1),line(u,z,n),'bullish'); down=crossed(line(l,q,n-1),line(l,q,n),'bearish')
    if not (up or down): return out
    d='bullish' if up else 'bearish'; lines=[(u[0],u[1],n,line(u,z,n)),(l[0],l[1],n,line(l,q,n))]
    prior=float(rows[max(0,ps[0][0]-12)].close); impulse=(float(rows[ps[0][0]].close)-prior)/prior
    context='continuation' if (impulse>0)==up else 'reversal'
    if abs(us)<=flat and abs(ls)<=flat: emit(d+'_rectangle',d,ps,lines,context)
    elif end<width*.8:
        if us>flat and ls>us and down: emit('rising_wedge',d,ps,lines,context)
        elif ls<-flat and us<ls and up: emit('falling_wedge',d,ps,lines,context)
        elif abs(us)<=flat and ls>flat: emit('ascending_triangle',d,ps,lines)
        elif abs(ls)<=flat and us<-flat: emit('descending_triangle',d,ps,lines)
        elif us<-flat and ls>flat:
            emit('symmetrical_triangle',d,ps,lines)
            if abs(impulse)>=.05 and n-ps[0][0]<=30 and (impulse>0)==up: emit(d+'_pennant',d,ps,lines,'continuation')
    return out
