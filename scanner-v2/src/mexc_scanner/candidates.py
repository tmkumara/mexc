"""Research-only candidate snapshot ledger; separate SQLite file."""
import json, sqlite3
from contextlib import closing

def persist(path, timestamp, ranked):
    payload=json.dumps(ranked,sort_keys=True,default=str)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS snapshots (time TEXT PRIMARY KEY, payload TEXT NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS candidates (symbol TEXT PRIMARY KEY, direction TEXT NOT NULL, state TEXT NOT NULL, updated TEXT NOT NULL)')
        db.execute('BEGIN IMMEDIATE')
        old=db.execute('SELECT payload FROM snapshots WHERE time=?',(timestamp,)).fetchone()
        if old:
            if old[0]!=payload: raise ValueError('Conflicting snapshot')
            return
        latest=db.execute('SELECT max(time) FROM snapshots').fetchone()[0]
        if latest and timestamp<=latest: raise ValueError('Out of order snapshot')
        db.execute("UPDATE candidates SET state='inactive',updated=? WHERE state='active'",(timestamp,))
        for r in ranked:
            if r['score']>=65:
                db.execute("INSERT INTO candidates VALUES (?,?, 'active',?) ON CONFLICT(symbol) DO UPDATE SET direction=excluded.direction,state=excluded.state,updated=excluded.updated",(r['symbol'],r['direction'],timestamp))
        db.execute('INSERT INTO snapshots VALUES (?,?)',(timestamp,payload))
