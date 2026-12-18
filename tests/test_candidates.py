from contextlib import closing
from mexc_scanner.candidates import persist
import sqlite3, pytest

def test_lifecycle(tmp_path):
    p=tmp_path/'x.db'; r=[dict(symbol='X',direction='bullish',score=70)]
    persist(p,'1',r); persist(p,'1',r)
    with pytest.raises(ValueError): persist(p,'1',[])
    persist(p,'2',[])
    with closing(sqlite3.connect(p)) as db, db: assert db.execute('SELECT state FROM candidates').fetchone()==('inactive',)
    with pytest.raises(ValueError): persist(p,'0',r)


def test_connection_cleanup():
    from tempfile import TemporaryDirectory
    from pathlib import Path
    with TemporaryDirectory() as tmp:
        p=Path(tmp)/'candidates.db'
        r=[dict(symbol='X',direction='bullish',score=70)]
        persist(p,'1',r)
        persist(p,'1',r)
        with pytest.raises(ValueError): persist(p,'1',[])
        with pytest.raises(ValueError): persist(p,'0',r)
        p.unlink()
        assert not p.exists()
