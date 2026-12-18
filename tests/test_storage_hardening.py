import asyncio
import pytest
from mexc_scanner.config.settings import StorageSettings
from mexc_scanner.storage import database
from mexc_scanner.storage.writer import Writer
from mexc_scanner.storage.repositories import put_checkpoint, get_checkpoint


def test_migration_upgrade_and_rollback(tmp_path, monkeypatch):
    async def run():
        settings = StorageSettings(directory=str(tmp_path))
        async with database.connect(settings) as db:
            await database.migrate(db)
            original = database.MIGRATIONS
            monkeypatch.setattr(database, 'MIGRATIONS', original + (('CREATE TABLE upgrade_test (id INTEGER)', 'INVALID SQL'),))
            with pytest.raises(Exception):
                await database.migrate(db)
            async with db.execute("SELECT name FROM sqlite_master WHERE name='upgrade_test'") as cur:
                assert await cur.fetchone() is None
            monkeypatch.setattr(database, 'MIGRATIONS', original + (('CREATE TABLE upgrade_test (id INTEGER)',),))
            await database.migrate(db)
            await database.migrate(db)
            async with db.execute('SELECT version FROM schema_migrations ORDER BY version') as cur:
                assert await cur.fetchall() == [(i,) for i in range(1, len(original)+2)]
    asyncio.run(run())


def test_worker_cancel(tmp_path):
    async def run():
        settings = StorageSettings(directory=str(tmp_path))
        entered = asyncio.Event()
        with pytest.raises(asyncio.CancelledError):
            async with Writer(settings) as writer:
                async def work(db):
                    await put_checkpoint(db, 'test', 1, 1)
                    entered.set()
                    await asyncio.Event().wait()
                pending = asyncio.create_task(writer.submit(work))
                await asyncio.wait_for(entered.wait(), 5)
                queued = asyncio.create_task(writer.submit(lambda db: put_checkpoint(db, 'queued', 1, 1)))
                await asyncio.sleep(0)
                writer.task.cancel()
                for task in (pending, queued):
                    with pytest.raises(RuntimeError):
                        await asyncio.wait_for(task, 5)
        async with database.connect(settings) as db:
            assert await get_checkpoint(db, 'test') is None
            assert await get_checkpoint(db, 'queued') is None
    asyncio.run(run())