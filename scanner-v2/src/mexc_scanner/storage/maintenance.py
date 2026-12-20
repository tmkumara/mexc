import sqlite3
from pathlib import Path
from datetime import timedelta
from .repositories import epoch_ms


def backup_database(source, destination):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if not source.is_file() or source == destination:
        raise ValueError('Invalid backup source')
    destination.parent.mkdir(parents=True,exist_ok=True)
    with destination.open('xb'):
        pass
    try:
        with sqlite3.connect(source.as_uri()+'?mode=ro',uri=True) as src, sqlite3.connect(destination) as dst:
            src.backup(dst)
            if dst.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                raise RuntimeError('Backup integrity failure')
            if dst.execute('PRAGMA foreign_key_check').fetchone() is not None:
                raise RuntimeError('Backup foreign key failure')
    except BaseException:
        destination.unlink(missing_ok=True)
        raise
    return destination


def restore_database(backup, new_destination):
    # Restore only to a new file; activation is an explicit offline operation.
    return backup_database(backup,new_destination)


async def prune_priority(db, now, retention_days, *, evidence_archived=False):
    if retention_days < 1 or not evidence_archived:
        raise ValueError('Retention requires archived evidence and positive days')
    cutoff = epoch_ms(now-timedelta(days=retention_days))
    async with db.execute("DELETE FROM market_snapshots WHERE kind='priority' AND captured_at < ?",(cutoff,)) as cur:
        return cur.rowcount
