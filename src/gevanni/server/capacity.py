"""One allocation of the service and submission capacities on their event loop."""

import asyncio
from collections import Counter
from contextlib import asynccontextmanager


class UnitCapacity:
    def __init__(self, limit: int) -> None:
        if type(limit) is not int or limit < 1:
            raise ValueError("max_concurrency must be a positive integer")
        self.limit = limit
        self.active = Counter()
        self.changed = asyncio.Condition()

    async def wake(self) -> None:
        async with self.changed:
            self.changed.notify_all()

    @asynccontextmanager
    async def acquire(self, identifier: str, job_limit: int, stop: asyncio.Event | None = None):
        async with self.changed:
            await self.changed.wait_for(
                lambda: (
                    (stop is not None and stop.is_set())
                    or (self.active.total() < self.limit and self.active[identifier] < job_limit)
                )
            )
            acquired = stop is None or not stop.is_set()
            if acquired:
                self.active[identifier] += 1
        try:
            yield acquired
        finally:
            if acquired:
                async with self.changed:
                    self.active[identifier] -= 1
                    if not self.active[identifier]:
                        del self.active[identifier]
                    self.changed.notify_all()
