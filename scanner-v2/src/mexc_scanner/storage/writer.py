import asyncio
from .database import connect, migrate, transaction

class Writer:
    def __init__(self, settings):
        self.settings = settings
        self.queue = asyncio.Queue(settings.writer_queue_capacity)
        self.lock = asyncio.Lock()
        self.task = None
        self.closed = False

    async def __aenter__(self):
        self.context = connect(self.settings)
        self.db = await self.context.__aenter__()
        try:
            await migrate(self.db)
        except BaseException:
            await self.context.__aexit__(None,None,None)
            raise
        self.task = asyncio.create_task(self.run())
        self.task.add_done_callback(self._worker_done)
        return self

    async def submit(self, operation):
        async with self.lock:
            if self.closed or self.task is None or self.task.done():
                raise RuntimeError('Writer not running')
            future = asyncio.get_running_loop().create_future()
            await self.queue.put((operation,future))
            if self.task.done() and not future.done():
                future.set_exception(RuntimeError("Writer stopped"))
        return await future

    def _worker_done(self, task):
        self.closed = True
        while not self.queue.empty():
            item = self.queue.get_nowait()
            if item is not None and not item[1].done():
                item[1].set_exception(RuntimeError('Writer stopped'))
            self.queue.task_done()

    async def run(self):
        while True:
            item = await self.queue.get()
            try:
                if item is None:
                    return
                operation,future = item
                try:
                    async with transaction(self.db):
                        result = await operation(self.db)
                except asyncio.CancelledError:
                    if not future.done():
                        future.set_exception(RuntimeError('Writer cancelled'))
                    raise
                except Exception as exc:
                    if not future.done():
                        future.set_exception(exc)
                else:
                    if not future.done():
                        future.set_result(result)
            finally:
                self.queue.task_done()

    async def __aexit__(self,*args):
        async with self.lock:
            self.closed = True
            if not self.task.done():
                await self.queue.put(None)
        try:
            await self.task
        finally:
            await self.context.__aexit__(*args)
