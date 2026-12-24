import asyncio
import unittest
from unittest.mock import AsyncMock

from bot.timer_manager import TimerManager
from tests.clock import ManualClock


class TimerManagerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.clock = ManualClock()

        self.manager = TimerManager(
            clock=self.clock.time,
            sleep=self.clock.sleep,
        )

        self.key = (100, 1)
        self.notify = AsyncMock()

        self.addAsyncCleanup(self.manager.close)

    async def test_timer_expires_once(self):
        self.manager.start(self.key, 10, self.notify)

        pending = await self.clock.next_sleep()

        self.assertEqual(pending.deadline, 10)
        self.notify.assert_not_awaited()

        self.clock.wake(pending)
        await pending.task

        self.notify.assert_awaited_once_with()
        self.assertFalse(self.manager.cancel(self.key))

    async def test_deadline_starts_at_installation(self):
        self.manager.start(self.key, 10, self.notify)

        # Задача таймера ещё не получила управление.
        self.clock.now = 3

        pending = await self.clock.next_sleep()

        self.assertEqual(pending.deadline, 10)

        self.clock.wake(pending)
        await pending.task

        self.notify.assert_awaited_once_with()

    async def test_early_wakeup(self):
        self.manager.start(self.key, 10, self.notify)

        first = await self.clock.next_sleep()

        self.clock.now = 4
        first.event.set()

        second = await self.clock.next_sleep()

        self.assertEqual(second.deadline, 10)
        self.notify.assert_not_awaited()

        self.clock.wake(second)
        await second.task

        self.notify.assert_awaited_once_with()

    async def test_cancel_active_timer(self):
        self.manager.start(self.key, 10, self.notify)

        pending = await self.clock.next_sleep()

        self.assertTrue(self.manager.cancel(self.key))
        self.assertFalse(self.manager.cancel(self.key))

        with self.assertRaises(asyncio.CancelledError):
            await pending.task

        self.clock.wake(pending)

        self.notify.assert_not_awaited()

    async def test_cancel_before_task_starts(self):
        self.manager.start(self.key, 10, self.notify)

        self.assertTrue(self.manager.cancel(self.key))

        await self.manager.close()

        self.notify.assert_not_awaited()

    async def test_cancel_missing_timer(self):
        self.assertFalse(self.manager.cancel(self.key))

    async def test_replacement(self):
        old_notify = AsyncMock()
        new_notify = AsyncMock()

        self.manager.start(self.key, 10, old_notify)
        old = await self.clock.next_sleep()

        self.manager.start(self.key, 20, new_notify)

        with self.assertRaises(asyncio.CancelledError):
            await old.task

        new = await self.clock.next_sleep()

        self.assertEqual(new.deadline, 20)

        self.clock.wake(new)
        await new.task

        old_notify.assert_not_awaited()
        new_notify.assert_awaited_once_with()

    async def test_old_cleanup_cannot_remove_new_timer(self):
        self.manager.start(self.key, 10, self.notify)
        old = await self.clock.next_sleep()

        new_notify = AsyncMock()

        self.manager.start(self.key, 20, new_notify)

        with self.assertRaises(asyncio.CancelledError):
            await old.task

        new = await self.clock.next_sleep()

        self.assertTrue(self.manager.cancel(self.key))

        with self.assertRaises(asyncio.CancelledError):
            await new.task

        self.notify.assert_not_awaited()
        new_notify.assert_not_awaited()

    async def test_cancel_at_expiration_boundary(self):
        self.manager.start(self.key, 10, self.notify)

        pending = await self.clock.next_sleep()

        # Ожидание завершено, задача ещё не продолжила выполнение.
        self.clock.wake(pending)

        self.assertTrue(self.manager.cancel(self.key))

        with self.assertRaises(asyncio.CancelledError):
            await pending.task

        self.notify.assert_not_awaited()

    async def test_cancel_after_notification_started(self):
        started = asyncio.Event()
        release = asyncio.Event()

        async def send():
            started.set()
            await release.wait()

        notify = AsyncMock(side_effect=send)

        self.manager.start(self.key, 10, notify)

        pending = await self.clock.next_sleep()
        self.clock.wake(pending)

        await started.wait()

        self.assertFalse(self.manager.cancel(self.key))

        release.set()
        await pending.task

        notify.assert_awaited_once_with()

    async def test_replacement_during_notification(self):
        started = asyncio.Event()
        release = asyncio.Event()

        async def send():
            started.set()
            await release.wait()

        old_notify = AsyncMock(side_effect=send)
        new_notify = AsyncMock()

        self.manager.start(self.key, 5, old_notify)

        old = await self.clock.next_sleep()
        self.clock.wake(old)

        await started.wait()

        self.manager.start(self.key, 10, new_notify)

        new = await self.clock.next_sleep()

        release.set()
        await old.task

        self.clock.wake(new)
        await new.task

        old_notify.assert_awaited_once_with()
        new_notify.assert_awaited_once_with()

    async def test_independent_keys(self):
        keys = (
            (100, 1),
            (100, 2),
            (200, 1),
        )

        notifications = [AsyncMock() for _ in keys]
        pending = []

        for key, notify in zip(keys, notifications):
            self.manager.start(key, 10, notify)
            pending.append(await self.clock.next_sleep())

        self.assertTrue(self.manager.cancel(keys[0]))

        with self.assertRaises(asyncio.CancelledError):
            await pending[0].task

        for item in pending[1:]:
            self.clock.wake(item)
            await item.task

        notifications[0].assert_not_awaited()
        notifications[1].assert_awaited_once_with()
        notifications[2].assert_awaited_once_with()

    async def test_notification_error(self):
        failing = AsyncMock(side_effect=RuntimeError("Send failed"))

        self.manager.start(self.key, 5, failing)

        pending = await self.clock.next_sleep()

        with self.assertLogs("bot.timer_manager", level="ERROR"):
            self.clock.wake(pending)
            await pending.task

        self.assertFalse(self.manager.cancel(self.key))

        self.manager.start(self.key, 5, self.notify)

        next_timer = await self.clock.next_sleep()

        self.clock.wake(next_timer)
        await next_timer.task

        self.notify.assert_awaited_once_with()

    async def test_close_cancels_all_timers(self):
        self.manager.start((100, 1), 10, self.notify)
        first = await self.clock.next_sleep()

        self.manager.start((100, 2), 20, self.notify)
        second = await self.clock.next_sleep()

        await self.manager.close()

        self.assertTrue(first.task.cancelled())
        self.assertTrue(second.task.cancelled())

        self.assertFalse(self.manager.cancel((100, 1)))
        self.assertFalse(self.manager.cancel((100, 2)))

        self.notify.assert_not_awaited()

    async def test_close_cancels_notification_in_progress(self):
        started = asyncio.Event()
        release = asyncio.Event()

        async def send():
            started.set()
            await release.wait()

        notify = AsyncMock(side_effect=send)

        self.manager.start(self.key, 5, notify)

        pending = await self.clock.next_sleep()
        self.clock.wake(pending)

        await started.wait()

        await self.manager.close()

        self.assertTrue(pending.task.cancelled())
        notify.assert_awaited_once_with()

    async def test_close_is_idempotent(self):
        await self.manager.close()
        await self.manager.close()

        with self.assertRaises(RuntimeError):
            self.manager.start(self.key, 5, self.notify)
