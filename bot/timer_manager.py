import asyncio
import logging
import time
from collections.abc import Awaitable, Callable

logger = logging.getLogger(__name__)

TimerKey = tuple[int, int]
Notify = Callable[[], Awaitable[None]]
Clock = Callable[[], float]
Sleep = Callable[[float], Awaitable[None]]


class TimerManager:
    def __init__(
        self,
        *,
        clock: Clock = time.monotonic,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        self._clock = clock
        self._sleep = sleep

        self._active: dict[TimerKey, asyncio.Task[None]] = {}
        self._tasks: set[asyncio.Task[None]] = set()

        self._closed = False

    def start(
        self,
        key: TimerKey,
        seconds: int,
        notify: Notify,
    ) -> None:
        if self._closed:
            raise RuntimeError("Менеджер таймеров остановлен.")

        if seconds <= 0:
            raise ValueError("Продолжительность должна быть положительной.")

        deadline = self._clock() + seconds

        task = asyncio.create_task(self._run(key, deadline, notify))

        previous = self._active.get(key)

        self._active[key] = task
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

        if previous is not None:
            previous.cancel()

    def cancel(self, key: TimerKey) -> bool:
        task = self._active.pop(key, None)

        if task is None:
            return False

        task.cancel()
        return True

    async def _run(
        self,
        key: TimerKey,
        deadline: float,
        notify: Notify,
    ) -> None:
        task = asyncio.current_task()

        try:
            while True:
                remaining = deadline - self._clock()

                if remaining <= 0:
                    break

                await self._sleep(remaining)

            # Только текущий таймер может отправить уведомление.
            if self._active.get(key) is not task:
                return

            # С этого момента таймер завершён и недоступен для отмены.
            del self._active[key]

            await notify()

        except asyncio.CancelledError:
            raise

        except Exception as exc:
            logger.error(
                "Ошибка выполнения таймера для ключа %s: %s",
                key,
                type(exc).__name__,
            )

        finally:
            # Завершение старой задачи не должно удалить новый таймер.
            if self._active.get(key) is task:
                del self._active[key]

    async def close(self) -> None:
        self._closed = True
        self._active.clear()

        tasks = tuple(self._tasks)

        for task in tasks:
            task.cancel()

        if tasks:
            await asyncio.gather(
                *tasks,
                return_exceptions=True,
            )

        self._tasks.clear()
