import re
from pathlib import Path

from dotenv import dotenv_values


ENV_PATH = Path(__file__).resolve().parent.parent / ".env"

TOKEN_PATTERN = re.compile(r"[1-9][0-9]*:[A-Za-z0-9_-]+")


class ConfigError(ValueError):
    """Ошибка конфигурации приложения."""


def load_token() -> str:
    try:
        config = dotenv_values(
            ENV_PATH,
            encoding="utf-8-sig",
            interpolate=False,
        )
    except (OSError, UnicodeError) as exc:
        raise ConfigError(
            "Не удалось прочитать файл .env."
        ) from exc

    token = config.get("BOT_TOKEN")

    if not token:
        raise ConfigError(
            "Токен не указан. Заполните BOT_TOKEN в файле .env."
        )

    if TOKEN_PATTERN.fullmatch(token) is None:
        raise ConfigError(
            "Некорректный формат BOT_TOKEN в файле .env."
        )

    return token