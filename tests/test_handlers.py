import asyncio
import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, Mock, call

from aiogram import Bot
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramConflictError,
)
from aiogram.methods import GetUpdates, SendMessage
from aiogram.types import Chat, Message, Update, User

from bot.handlers import CommandHandlers
from bot.timer_manager import TimerManager
from main import poll
from tests.clock import ManualClock


def make_message(
    text: str | None,
    *,
    chat_id: int = 100,
    user_id: int | None = 1,
    message_id: int = 1,
) -> Message:
    user = None

    if user_id is not None:
        user = User(
            id=user_id,
            is_bot=False,
            first_name="Test",
        )

    return Message(
        message_id=message_id,
        date=datetime(2025, 1, 1, tzinfo=timezone.utc),
        chat=Chat(id=chat_id, type="group"),
        from_user=user,
        text=text,
    )


def api_error() -> TelegramBadRequest:
    return TelegramBadRequest(
        method=SendMessage(chat_id=100, text="Test"),
        message="Test API error",
    )


class HandlerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.clock = ManualClock()

        self.bot = Mock(spec=Bot)
        self.bot.send_message = AsyncMock()
        self.bot.get_updates = AsyncMock()

        self.timers = TimerManager(
            clock=self.clock.time,
            sleep=self.clock.sleep,
        )

        self.handlers = CommandHandlers(
            self.bot,
            ("TestBot",),
            self.timers,
        )

        self.addAsyncCleanup(self.handlers.close)

    async def command(
        self,
        text: str,
        *,
        chat_id: int = 100,
        user_id: int = 1,
    ) -> None:
        worker = self.handlers.submit(
            make_message(
                text,
                chat_id=chat_id,
                user_id=user_id,
            )
        )

        self.assertIsNotNone(worker)

        if worker is not None:
            await worker

    def messages(self) -> list[str]:
        return [item.kwargs["text"] for item in self.bot.send_message.await_args_list]

    async def test_start_and_help(self):
        await self.command("/start")
        await self.command("/help")

        messages = self.messages()

        self.assertEqual(len(messages), 2)

        self.assertIn("Привет", messages[0])
        self.assertIn("/timer", messages[0])

        for command in ("/start", "/help", "/timer", "/cancel"):
            self.assertIn(command, messages[1])

    async def test_timer_and_expiration(self):
        await self.command("/timer 90s")

        pending = await self.clock.next_sleep()

        self.assertEqual(pending.deadline, 90)

        self.clock.wake(pending)
        await pending.task

        self.assertEqual(
            self.bot.send_message.await_args_list,
            [
                call(
                    chat_id=100,
                    text="Таймер на 1 минуту 30 секунд установлен",
                ),
                call(
                    chat_id=100,
                    text="Время вышло!",
                ),
            ],
        )

    async def test_duration_variants(self):
        cases = (
            ("/timer 30s", "30 секунд"),
            ("/timer 10m", "10 минут"),
            ("/timer 2h", "2 часа"),
            ("/timer 10m30s", "10 минут 30 секунд"),
            ("/timer 1H 15M 30S", "1 час 15 минут 30 секунд"),
            ("/timer 3661s", "1 час 1 минуту 1 секунду"),
            ("/timer   30s  10m   ", "10 минут 30 секунд"),
        )

        for command, expected in cases:
            with self.subTest(command=command):
                await self.command(command)

                self.assertEqual(
                    self.messages()[-1],
                    f"Таймер на {expected} установлен",
                )

    async def test_invalid_input(self):
        cases = (
            "/timer",
            "/timer   ",
            "/timer 0s",
            "/timer 10 m",
            "/timer 10m abc",
            "/timer 10m 20M",
            "/timer 24h 1s",
            "/timer " + "9" * 10_000 + "s",
        )

        for command in cases:
            with self.subTest(command=command[:50]):
                await self.command(command)

                response = self.messages()[-1]

                self.assertIn("Ошибка:", response)
                self.assertIn("/timer 10m 30s", response)

        await self.command("/cancel")

        self.assertEqual(
            self.messages()[-1],
            "У вас нет активного таймера.",
        )

    async def test_cancel(self):
        await self.command("/timer 5s")

        pending = await self.clock.next_sleep()

        await self.command("/cancel")

        with self.assertRaises(asyncio.CancelledError):
            await pending.task

        self.clock.wake(pending)

        await self.command("/cancel")

        self.assertEqual(
            self.messages(),
            [
                "Таймер на 5 секунд установлен",
                "Таймер отменён",
                "У вас нет активного таймера.",
            ],
        )

    async def test_cancel_without_timer(self):
        await self.command("/cancel")

        self.assertEqual(
            self.messages(),
            ["У вас нет активного таймера."],
        )

    async def test_invalid_input_preserves_timer(self):
        await self.command("/timer 5s")

        old = await self.clock.next_sleep()

        await self.command("/timer abc")

        self.assertIn("Ошибка:", self.messages()[-1])

        self.clock.wake(old)
        await old.task

        self.assertEqual(self.messages()[-1], "Время вышло!")
        self.assertEqual(self.messages().count("Время вышло!"), 1)

    async def test_successful_replacement(self):
        await self.command("/timer 5s")

        old = await self.clock.next_sleep()

        await self.command("/timer 10s")

        new = await self.clock.next_sleep()

        with self.assertRaises(asyncio.CancelledError):
            await old.task

        self.clock.wake(new)
        await new.task

        self.assertEqual(
            self.messages(),
            [
                "Таймер на 5 секунд установлен",
                "Таймер на 10 секунд установлен",
                "Время вышло!",
            ],
        )

    async def test_confirmation_failure_preserves_timer(self):
        await self.command("/timer 5s")

        old = await self.clock.next_sleep()

        self.bot.send_message.side_effect = api_error()

        with self.assertLogs("bot.handlers", level="ERROR"):
            await self.command("/timer 10s")

        self.bot.send_message.side_effect = None

        self.clock.wake(old)
        await old.task

        self.assertEqual(self.messages()[-1], "Время вышло!")

        await self.command("/cancel")

        self.assertEqual(
            self.messages()[-1],
            "У вас нет активного таймера.",
        )

    async def test_countdown_starts_after_confirmation(self):
        started = asyncio.Event()
        release = asyncio.Event()

        async def send(*, chat_id, text):
            started.set()
            await release.wait()

        self.bot.send_message.side_effect = send

        worker = self.handlers.submit(make_message("/timer 10s"))

        await started.wait()

        self.clock.now = 50

        release.set()

        if worker is not None:
            await worker

        pending = await self.clock.next_sleep()

        self.assertEqual(pending.deadline, 60)

        self.clock.wake(pending)
        await pending.task

        self.assertEqual(
            self.messages(),
            [
                "Таймер на 10 секунд установлен",
                "Время вышло!",
            ],
        )

    async def test_old_timer_expires_during_confirmation(self):
        await self.command("/timer 5s")

        old = await self.clock.next_sleep()

        started = asyncio.Event()
        release = asyncio.Event()
        delivered = []

        async def send(*, chat_id, text):
            if text == "Таймер на 10 секунд установлен":
                started.set()
                await release.wait()

            delivered.append(text)

        self.bot.send_message.side_effect = send

        worker = self.handlers.submit(make_message("/timer 10s"))

        await started.wait()

        self.clock.wake(old)
        await old.task

        self.assertEqual(delivered, ["Время вышло!"])

        release.set()

        if worker is not None:
            await worker

        new = await self.clock.next_sleep()

        self.assertEqual(new.deadline, 15)

        self.clock.wake(new)
        await new.task

        self.assertEqual(
            delivered,
            [
                "Время вышло!",
                "Таймер на 10 секунд установлен",
                "Время вышло!",
            ],
        )

    async def test_command_order_for_same_key(self):
        started = asyncio.Event()
        release = asyncio.Event()

        async def send(*, chat_id, text):
            if text == "Таймер на 5 секунд установлен":
                started.set()
                await release.wait()

        self.bot.send_message.side_effect = send

        first = self.handlers.submit(make_message("/timer 5s"))

        await started.wait()

        self.handlers.submit(make_message("/timer 10s"))
        self.handlers.submit(make_message("/cancel"))
        self.handlers.submit(make_message("/cancel"))

        self.assertEqual(
            self.messages(),
            ["Таймер на 5 секунд установлен"],
        )

        release.set()

        if first is not None:
            await first

        await self.handlers.close()

        self.assertEqual(
            self.messages(),
            [
                "Таймер на 5 секунд установлен",
                "Таймер на 10 секунд установлен",
                "Таймер отменён",
                "У вас нет активного таймера.",
            ],
        )

    async def test_independent_keys_during_network_wait(self):
        started = asyncio.Event()
        release = asyncio.Event()

        async def send(*, chat_id, text):
            if text == "Таймер на 5 секунд установлен":
                started.set()
                await release.wait()

        self.bot.send_message.side_effect = send

        first = self.handlers.submit(make_message("/timer 5s", chat_id=100, user_id=1))

        await started.wait()

        await self.command("/timer 10s", chat_id=100, user_id=2)
        await self.command("/timer 15s", chat_id=200, user_id=1)

        if first is not None:
            self.assertFalse(first.done())

        self.assertEqual(
            self.messages(),
            [
                "Таймер на 5 секунд установлен",
                "Таймер на 10 секунд установлен",
                "Таймер на 15 секунд установлен",
            ],
        )

        release.set()

        if first is not None:
            await first

    async def test_cancel_only_for_current_user_and_chat(self):
        await self.command("/timer 5s", chat_id=100, user_id=1)
        first = await self.clock.next_sleep()

        await self.command("/timer 6s", chat_id=100, user_id=2)
        second = await self.clock.next_sleep()

        await self.command("/timer 7s", chat_id=200, user_id=1)
        third = await self.clock.next_sleep()

        await self.command("/cancel", chat_id=100, user_id=1)

        with self.assertRaises(asyncio.CancelledError):
            await first.task

        self.clock.wake(second)
        await second.task

        self.clock.wake(third)
        await third.task

        notifications = [
            item.kwargs["chat_id"]
            for item in self.bot.send_message.await_args_list
            if item.kwargs["text"] == "Время вышло!"
        ]

        self.assertEqual(notifications, [100, 200])

    async def test_cancel_confirmation_error(self):
        await self.command("/timer 5s")

        pending = await self.clock.next_sleep()

        self.bot.send_message.side_effect = api_error()

        with self.assertLogs("bot.handlers", level="ERROR"):
            await self.command("/cancel")

        self.bot.send_message.side_effect = None

        with self.assertRaises(asyncio.CancelledError):
            await pending.task

        await self.command("/cancel")

        self.assertEqual(
            self.messages()[-1],
            "У вас нет активного таймера.",
        )

        self.assertNotIn("Время вышло!", self.messages())

    async def test_notification_api_error(self):
        await self.command("/timer 5s")

        pending = await self.clock.next_sleep()

        self.bot.send_message.side_effect = api_error()

        with self.assertLogs("bot.timer_manager", level="ERROR"):
            self.clock.wake(pending)
            await pending.task

        self.bot.send_message.side_effect = None

        await self.command("/cancel")

        self.assertEqual(
            self.messages()[-1],
            "У вас нет активного таймера.",
        )

        await self.command("/timer 10s")

        next_timer = await self.clock.next_sleep()

        self.clock.wake(next_timer)
        await next_timer.task

        self.assertEqual(self.messages()[-1], "Время вышло!")

    async def test_queue_continues_after_api_error(self):
        self.bot.send_message.side_effect = [
            api_error(),
            None,
        ]

        with self.assertLogs("bot.handlers", level="ERROR"):
            worker = self.handlers.submit(make_message("/timer 5s"))

            self.handlers.submit(make_message("/cancel"))

            if worker is not None:
                await worker

        self.assertEqual(
            self.messages(),
            [
                "Таймер на 5 секунд установлен",
                "У вас нет активного таймера.",
            ],
        )

    async def test_cancel_after_expiration_started(self):
        await self.command("/timer 5s")

        pending = await self.clock.next_sleep()

        started = asyncio.Event()
        release = asyncio.Event()

        async def send(*, chat_id, text):
            if text == "Время вышло!":
                started.set()
                await release.wait()

        self.bot.send_message.side_effect = send

        self.clock.wake(pending)

        await started.wait()

        await self.command("/cancel")

        self.assertEqual(
            self.messages()[-1],
            "У вас нет активного таймера.",
        )

        release.set()
        await pending.task

        self.assertEqual(
            self.messages().count("Время вышло!"),
            1,
        )

    async def test_group_commands(self):
        await self.command("/timer@TestBot 5s")

        pending = await self.clock.next_sleep()

        await self.command("/cancel@testbot")

        with self.assertRaises(asyncio.CancelledError):
            await pending.task

        self.assertEqual(
            self.messages(),
            [
                "Таймер на 5 секунд установлен",
                "Таймер отменён",
            ],
        )

    async def test_ignored_messages(self):
        messages = (
            make_message(None),
            make_message("Обычное сообщение"),
            make_message("/unknown"),
            make_message("/timerXYZ 5s"),
            make_message("/timer@OtherBot 5s"),
            make_message("/timer 5s", user_id=None),
        )

        for message in messages:
            with self.subTest(text=message.text):
                self.assertIsNone(self.handlers.submit(message))

        self.bot.send_message.assert_not_awaited()

    async def test_shutdown_during_confirmation(self):
        started = asyncio.Event()
        release = asyncio.Event()

        async def send(*, chat_id, text):
            started.set()
            await release.wait()

        self.bot.send_message.side_effect = send

        worker = self.handlers.submit(make_message("/timer 5s"))

        await started.wait()

        self.handlers.submit(make_message("/timer 10s"))

        await self.handlers.close()

        if worker is not None:
            self.assertTrue(worker.cancelled())

        self.assertEqual(
            self.bot.send_message.await_count,
            1,
        )

        self.assertIsNone(self.handlers.submit(make_message("/timer 15s")))

    async def test_polling_order_and_offset(self):
        updates = [
            Update(
                update_id=100,
                message=make_message(
                    "/timer 5s",
                    message_id=1,
                ),
            ),
            Update(
                update_id=101,
                message=make_message(
                    "/cancel",
                    message_id=2,
                ),
            ),
        ]

        finished = asyncio.Event()

        async def send(*, chat_id, text):
            if text == "Таймер отменён":
                finished.set()

        self.bot.send_message.side_effect = send

        calls = 0

        async def get_updates(**kwargs):
            nonlocal calls

            calls += 1

            if calls == 1:
                return updates

            await finished.wait()

            raise TelegramConflictError(
                method=GetUpdates(),
                message="Stop test polling",
            )

        self.bot.get_updates.side_effect = get_updates

        with self.assertRaises(TelegramConflictError):
            await poll(self.bot, self.handlers)

        requests = self.bot.get_updates.await_args_list

        self.assertEqual(len(requests), 2)
        self.assertIsNone(requests[0].kwargs["offset"])
        self.assertEqual(requests[1].kwargs["offset"], 102)

        self.assertEqual(
            self.messages(),
            [
                "Таймер на 5 секунд установлен",
                "Таймер отменён",
            ],
        )
