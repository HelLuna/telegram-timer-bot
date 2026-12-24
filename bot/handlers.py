import asyncio
import logging
import re
from collections import deque
from collections.abc import Iterable

from aiogram import Bot
from aiogram.types import Message

from bot.time_utils import (
    DurationError,
    format_duration,
    parse_duration,
)
from bot.timer_manager import TimerKey, TimerManager

logger = logging.getLogger(__name__)

COMMAND_PATTERN = re.compile(
    r"/(start|help|timer|cancel)" r"(?:@([A-Za-z0-9_]+))?" r"(?=\s|\Z)(.*)",
    re.DOTALL,
)

START_TEXT = (
    "Привет! Я помогу установить таймер.\n\n"
    "Например, отправьте /timer 30s.\n"
    "Для отмены используйте /cancel.\n"
    "Все команды доступны в /help."
)

HELP_TEXT = (
    "Доступные команды:\n\n"
    "/start — начать работу\n"
    "/help — показать справку\n"
    "/timer — установить таймер\n"
    "/cancel — отменить таймер\n\n"
    "Единицы времени:\n"
    "h — часы\n"
    "m — минуты\n"
    "s — секунды\n\n"
    "Примеры:\n"
    "/timer 30s\n"
    "/timer 10m\n"
    "/timer 2h\n"
    "/timer 10m30s\n"
    "/timer 1h 15m 30s\n\n"
    "Продолжительность — от 1 секунды до 24 часов.\n"
    "Каждую единицу можно указать только один раз.\n"
    "Новый таймер заменяет предыдущий в этом чате."
)

EXPIRED_TEXT = "🎉 Время вышло!"
CANCELLED_TEXT = "❌ Таймер отменён"
NO_TIMER_TEXT = "ℹ️ У вас нет активного таймера."

Command = tuple[str, str]


class CommandHandlers:
    def __init__(
        self,
        bot: Bot,
        usernames: Iterable[str],
        timers: TimerManager,
    ) -> None:
        self._bot = bot
        self._usernames = {username.lower() for username in usernames}
        self._timers = timers

        self._queues: dict[TimerKey, deque[Command]] = {}
        self._workers: dict[TimerKey, asyncio.Task[None]] = {}

        self._closed = False

    def submit(
        self,
        message: Message,
    ) -> asyncio.Task[None] | None:
        if self._closed:
            return None

        if message.from_user is None or message.text is None:
            return None

        if message.sender_chat is not None:
            return None

        match = COMMAND_PATTERN.fullmatch(message.text)

        if match is None:
            return None

        command, username, arguments = match.groups()

        if username is not None:
            if username.lower() not in self._usernames:
                return None

        key = (message.chat.id, message.from_user.id)

        queue = self._queues.get(key)

        if queue is None:
            queue = deque()
            self._queues[key] = queue

        queue.append((command, arguments))

        worker = self._workers.get(key)

        if worker is None:
            worker = asyncio.create_task(self._process_queue(key, queue))
            self._workers[key] = worker

        return worker

    async def _process_queue(
        self,
        key: TimerKey,
        queue: deque[Command],
    ) -> None:
        try:
            while queue and not self._closed:
                command, arguments = queue.popleft()

                try:
                    await self._handle(key, command, arguments)

                except asyncio.CancelledError:
                    raise

                except Exception as exc:
                    logger.error(
                        "Ошибка обработки команды /%s " "для ключа %s: %s",
                        command,
                        key,
                        type(exc).__name__,
                    )

        finally:
            self._queues.pop(key, None)
            self._workers.pop(key, None)

    async def _send(
        self,
        key: TimerKey,
        text: str,
    ) -> None:
        chat_id, _ = key

        await self._bot.send_message(
            chat_id=chat_id,
            text=text,
        )

    async def _handle(
        self,
        key: TimerKey,
        command: str,
        arguments: str,
    ) -> None:
        if command == "start":
            await self._send(key, START_TEXT)
            return

        if command == "help":
            await self._send(key, HELP_TEXT)
            return

        if command == "cancel":
            cancelled = self._timers.cancel(key)

            text = CANCELLED_TEXT if cancelled else NO_TIMER_TEXT

            await self._send(key, text)
            return

        if command == "timer":
            await self._handle_timer(key, arguments)

    async def _handle_timer(
        self,
        key: TimerKey,
        arguments: str,
    ) -> None:
        try:
            seconds = parse_duration(arguments)

        except DurationError as exc:
            await self._send(
                key,
                f"Ошибка: {exc}\n" "Пример: /timer 10m 30s",
            )
            return

        duration = format_duration(seconds)

        await self._send(
            key,
            f"Таймер на {duration} установлен",
        )

        if self._closed:
            return

        async def notify() -> None:
            await self._send(key, EXPIRED_TEXT)

        # До успешного подтверждения старый таймер остаётся активным.
        self._timers.start(key, seconds, notify)

    async def close(self) -> None:
        self._closed = True

        workers = tuple(self._workers.values())

        for worker in workers:
            worker.cancel()

        await self._timers.close()

        if workers:
            await asyncio.gather(
                *workers,
                return_exceptions=True,
            )

        self._workers.clear()
        self._queues.clear()
