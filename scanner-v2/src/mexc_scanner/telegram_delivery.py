"""Explicit private research delivery; no automatic or public posting."""
import json, sqlite3, urllib.request
from contextlib import closing

def deliver(path, projection, *, token=None, chat_id=None, enabled=False, transport=None):
    if projection.get('mode')!='research_only': raise ValueError('Research only')
    if not enabled: return 'disabled'
    if not token or not chat_id or int(chat_id)<=0: raise ValueError('Private chat credentials required')
    key=projection['id']
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS delivery (id TEXT PRIMARY KEY, state TEXT NOT NULL)')
        db.execute('BEGIN IMMEDIATE')
        if db.execute('SELECT 1 FROM delivery WHERE id=?',(key,)).fetchone(): return 'duplicate_or_pending'
        db.execute('INSERT INTO delivery VALUES (?,?)',(key,'pending'))
    payload={'chat_id':chat_id,'text':f"Research only | {projection['symbol']} | {projection['direction']} | hypothetical scenario"}
    try:
        if transport: result=transport(payload)
        else:
            req=urllib.request.Request('https://api.telegram.org/bot'+token+'/sendMessage',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'})
            with urllib.request.urlopen(req,timeout=10) as response: result=json.load(response)
        state='sent' if result.get('ok') is True else 'uncertain'
    except Exception: state='uncertain'
    with closing(sqlite3.connect(path)) as db, db: db.execute('UPDATE delivery SET state=? WHERE id=?',(state,key))
    return state
