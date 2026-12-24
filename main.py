import asyncio
import logging

from aiogram import Bot
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramConflictError,
    TelegramNetworkError,
    TelegramNotFound,
    TelegramRetryAfter,
    TelegramServerError,
    TelegramUnauthorizedError,
)
from aiogram.utils.token import TokenValidationError

from bot.config import ConfigError, load_token
from bot.handlers import CommandHandlers
from bot.timer_manager import TimerManager

logger = logging.getLogger(__name__)

POLLING_TIMEOUT = 30
REQUEST_TIMEOUT = 60
RECONNECT_DELAY = 3


async def poll(
    bot: Bot,
    handlers: CommandHandlers,
) -> None:
    offset: int | None = None

    while True:
        try:
            updates = await bot.get_updates(
                offset=offset,
                timeout=POLLING_TIMEOUT,
                request_timeout=REQUEST_TIMEOUT,
                allowed_updates=["message"],
            )

        except TelegramRetryAfter as exc:
            logger.warning(
                "Telegram ограничил частоту запросов. " "Повтор через %s с.",
                exc.retry_after,
            )
            await asyncio.sleep(exc.retry_after)
            continue

        except (
            TelegramNetworkError,
            TelegramServerError,
        ) as exc:
            logger.warning(
                "Ошибка соединения с Telegram (%s). " "Повтор через %s с.",
                type(exc).__name__,
                RECONNECT_DELAY,
            )
            await asyncio.sleep(RECONNECT_DELAY)
            continue

        # Команды попадают в очереди в порядке получения обновлений.
        for update in updates:
            if update.message is not None:
                handlers.submit(update.message)

            offset = update.update_id + 1


async def main() -> None:
    token = load_token()

    async with Bot(token=token) as bot:
        usernames = await bot.usernames()

        # Long Polling несовместим с активным webhook.
        await bot.delete_webhook(drop_pending_updates=False)

        timers = TimerManager()
        handlers = CommandHandlers(bot, usernames, timers)

        logger.info("Бот запущен. Long Polling активен.")

        try:
            await poll(bot, handlers)

        finally:
            logger.info("Завершение фоновых задач...")
            await handlers.close()
            logger.info("Бот остановлен.")


def run() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
    )

    try:
        asyncio.run(main())

    except KeyboardInterrupt:
        pass

    except ConfigError as exc:
        raise SystemExit(f"Ошибка конфигурации: {exc}") from None

    except TokenValidationError:
        raise SystemExit("Ошибка конфигурации: некорректный формат токена.") from None

    except (TelegramUnauthorizedError, TelegramNotFound):
        raise SystemExit(
            "Telegram отклонил токен. Проверьте BOT_TOKEN в .env."
        ) from None

    except TelegramConflictError:
        raise SystemExit(
            "Конфликт Long Polling. " "Остановите другие экземпляры этого бота."
        ) from None

    except TelegramNetworkError:
        raise SystemExit(
            "Не удалось подключиться к Telegram. " "Проверьте интернет-соединение."
        ) from None

    except TelegramAPIError as exc:
        raise SystemExit(f"Ошибка Telegram API: {type(exc).__name__}.") from None

    except Exception as exc:
        raise SystemExit(f"Непредвиденная ошибка: {type(exc).__name__}.") from None


if __name__ == "__main__":
    run()
