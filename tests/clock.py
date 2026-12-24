import asyncio
from dataclasses import dataclass


@dataclass
class PendingSleep:
    deadline: float
    event: asyncio.Event
    task: asyncio.Task[None]


class ManualClock:
    def __init__(self) -> None:
        self.now = 0.0
        self._pending: asyncio.Queue[PendingSleep] = asyncio.Queue()

    def time(self) -> float:
        return self.now

    async def sleep(self, delay: float) -> None:
        task = asyncio.current_task()

        if task is None:
            raise RuntimeError("Ожидание должно выполняться в задаче.")

        pending = PendingSleep(
            deadline=self.now + delay,
            event=asyncio.Event(),
            task=task,
        )

        self._pending.put_nowait(pending)

        await pending.event.wait()

    async def next_sleep(self) -> PendingSleep:
        return await self._pending.get()

    def wake(self, pending: PendingSleep) -> None:
        self.now = max(self.now, pending.deadline)
        pending.event.set()
