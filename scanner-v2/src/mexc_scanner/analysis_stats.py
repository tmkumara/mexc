import json
from collections import Counter, defaultdict

def metrics(values):
    c=Counter(values); w=c['won']+c['target']; l=c['lost']+c['stop']; n=w+l
    return dict(won=w,lost=l,resolved=n,rate=100*w/n if n else None,total=sum(c.values()))

def report(directory):
    def read(name):
        p=directory/name
        return json.loads(p.read_text(encoding='utf-8')) if p.exists() else []
    history=read('task-0015-outcomes.json'); groups=defaultdict(list)
    for r in history: groups[r['symbol']].append(r['outcome'])
    patterns=defaultdict(list)
    for r in history:
        for name in set(r.get('patterns',[])): patterns[name].append(r['outcome'])
    return dict(patterns={k:metrics(v) for k,v in patterns.items()},overall=metrics(r['outcome'] for r in history),symbols={k:metrics(v) for k,v in groups.items()},live=metrics(r['status'] for r in read('signal-history.json')))
