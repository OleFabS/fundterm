import asyncio
from collections.abc import Callable, Coroutine
from typing import Any


class SingleFlight:
    def __init__(self) -> None:
        self._tasks: dict[str, asyncio.Task[Any]] = {}
        self._waiters: dict[str, int] = {}
        self._background: dict[str, asyncio.Task[Any]] = {}

    async def run(self, key: str, load: Callable[[], Coroutine[Any, Any, Any]]) -> Any:
        task = self._tasks.get(key)
        if task is None:
            task = asyncio.create_task(load())
            self._tasks[key] = task

            def finished(done: asyncio.Task[Any]) -> None:
                if self._tasks.get(key) is done:
                    del self._tasks[key]
                    self._waiters.pop(key, None)
                if not done.cancelled():
                    done.exception()

            task.add_done_callback(finished)
        self._waiters[key] = self._waiters.get(key, 0) + 1
        try:
            return await asyncio.shield(task)
        finally:
            remaining = self._waiters.get(key, 0) - 1
            if remaining > 0:
                self._waiters[key] = remaining
            else:
                self._waiters.pop(key, None)
                if self._tasks.get(key) is task and not task.done():
                    del self._tasks[key]
                    task.cancel()

    def start_background(self, key: str, load: Callable[[], Coroutine[Any, Any, Any]]) -> bool:
        if key in self._tasks or key in self._background:
            return True
        task = asyncio.create_task(load())
        self._background[key] = task

        def finished(done: asyncio.Task[Any]) -> None:
            if self._background.get(key) is done:
                del self._background[key]
            if not done.cancelled():
                done.exception()

        task.add_done_callback(finished)
        return True

    def is_running(self, key: str) -> bool:
        return key in self._tasks or key in self._background

    async def wait(self, key: str) -> None:
        task = self._background.get(key) or self._tasks.get(key)
        if task is None:
            return
        try:
            await asyncio.shield(task)
        except Exception:
            pass

    async def drain(self) -> None:
        while self._background:
            tasks = list(self._background.values())
            await asyncio.gather(*tasks, return_exceptions=True)

    async def cancel_background(self) -> None:
        tasks = list(self._background.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._background.clear()
