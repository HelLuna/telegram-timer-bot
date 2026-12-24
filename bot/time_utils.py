import re

MAX_SECONDS = 24 * 60 * 60

UNIT_SECONDS = {
    "h": 3600,
    "m": 60,
    "s": 1,
}

COMPONENT_PATTERN = re.compile(r"([0-9]+)([hHmMsS]) *")

HOUR_FORMS = ("час", "часа", "часов")
MINUTE_FORMS = ("минуту", "минуты", "минут")
SECOND_FORMS = ("секунду", "секунды", "секунд")


class DurationError(ValueError):
    """Некорректная продолжительность таймера."""


def parse_duration(text: str) -> int:
    text = text.strip(" ")

    if not text:
        raise DurationError("Не указана продолжительность таймера.")

    total = 0
    position = 0
    used_units: set[str] = set()

    while position < len(text):
        match = COMPONENT_PATTERN.match(text, position)

        if match is None:
            raise DurationError(
                "Некорректный формат времени. "
                "Используйте целые числа и единицы h, m, s "
                "без пробела между числом и единицей."
            )

        digits, unit = match.groups()
        unit = unit.lower()

        if unit in used_units:
            raise DurationError(f"Единица измерения {unit} указана несколько раз.")

        used_units.add(unit)

        # Ограничиваем размер числа до преобразования в int.
        digits = digits.lstrip("0") or "0"

        if len(digits) > len(str(MAX_SECONDS)):
            raise DurationError("Продолжительность не может превышать 24 часа.")

        value = int(digits)
        total += value * UNIT_SECONDS[unit]

        if total > MAX_SECONDS:
            raise DurationError("Продолжительность не может превышать 24 часа.")

        position = match.end()

    if total == 0:
        raise DurationError("Продолжительность должна быть не меньше 1 секунды.")

    return total


def _plural(
    value: int,
    forms: tuple[str, str, str],
) -> str:
    if 11 <= value % 100 <= 14:
        return forms[2]

    last_digit = value % 10

    if last_digit == 1:
        return forms[0]

    if 2 <= last_digit <= 4:
        return forms[1]

    return forms[2]


def format_duration(seconds: int) -> str:
    if not 1 <= seconds <= MAX_SECONDS:
        raise DurationError("Продолжительность должна быть от 1 секунды до 24 часов.")

    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)

    components = (
        (hours, HOUR_FORMS),
        (minutes, MINUTE_FORMS),
        (seconds, SECOND_FORMS),
    )

    return " ".join(
        f"{value} {_plural(value, forms)}" for value, forms in components if value
    )
