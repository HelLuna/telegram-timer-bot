import unittest

from bot.time_utils import (
    DurationError,
    format_duration,
    parse_duration,
)


class ParseDurationTests(unittest.TestCase):
    def test_valid_input(self):
        cases = {
            "1s": 1,
            "30s": 30,
            "90s": 90,
            "120m": 7200,
            "10m30s": 630,
            "10m 30s": 630,
            "30s 10m": 630,
            "1H 30M": 5400,
            "0h 10m": 600,
            "1h 15m 30s": 4530,
            "30s15m1h": 4530,
            "  1h    2m   3s  ": 3723,
            "0001h0002m0003s": 3723,
            "0h0m1s": 1,
            "23h 59m 59s": 86399,
            "24h": 86400,
            "1440m": 86400,
            "86400s": 86400,
            "24h 0m 0s": 86400,
            "23h60m": 86400,
            "1m60s": 120,
        }

        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse_duration(text), expected)

    def test_invalid_input(self):
        cases = (
            "",
            "   ",
            "10",
            "10 m",
            "abc",
            "-10s",
            "+10s",
            "0s",
            "0h 0m",
            "0h0m0s",
            "1.5h",
            "1,5h",
            "10d",
            "10m abc",
            "abc 10m",
            "10m30",
            "1h-30m",
            "10m 20M",
            "1h1H",
            "1s2s",
            "25h",
            "24h 1s",
            "86401s",
            "1441m",
            "23h 60m 1s",
            "10ms",
            "s10",
            "10m\n30s",
            "10m\t30s",
            "10m!",
            "1e3s",
            "10м",
        )

        for text in cases:
            with self.subTest(text=text):
                with self.assertRaises(DurationError):
                    parse_duration(text)

    def test_excessively_large_numbers(self):
        for unit in ("s", "m", "h"):
            with self.subTest(unit=unit):
                text = "9" * 100_000 + unit

                with self.assertRaises(DurationError):
                    parse_duration(text)

    def test_many_leading_zeros(self):
        text = "0" * 100_000 + "1s"

        self.assertEqual(parse_duration(text), 1)

    def test_only_zeros(self):
        text = "0" * 100_000 + "s"

        with self.assertRaises(DurationError):
            parse_duration(text)

    def test_duplicate_units_have_clear_error(self):
        with self.assertRaisesRegex(
            DurationError,
            "несколько раз",
        ):
            parse_duration("1m2M")


class FormatDurationTests(unittest.TestCase):
    def test_normalization(self):
        cases = {
            1: "1 секунду",
            30: "30 секунд",
            60: "1 минуту",
            61: "1 минуту 1 секунду",
            90: "1 минуту 30 секунд",
            120: "2 минуты",
            3600: "1 час",
            3601: "1 час 1 секунду",
            3660: "1 час 1 минуту",
            3661: "1 час 1 минуту 1 секунду",
            4530: "1 час 15 минут 30 секунд",
            7200: "2 часа",
            86399: "23 часа 59 минут 59 секунд",
            86400: "24 часа",
        }

        for seconds, expected in cases.items():
            with self.subTest(seconds=seconds):
                self.assertEqual(
                    format_duration(seconds),
                    expected,
                )

    def test_second_forms(self):
        cases = {
            1: "1 секунду",
            2: "2 секунды",
            3: "3 секунды",
            4: "4 секунды",
            5: "5 секунд",
            10: "10 секунд",
            11: "11 секунд",
            12: "12 секунд",
            13: "13 секунд",
            14: "14 секунд",
            15: "15 секунд",
            21: "21 секунду",
            22: "22 секунды",
            24: "24 секунды",
            25: "25 секунд",
            31: "31 секунду",
            54: "54 секунды",
        }

        for seconds, expected in cases.items():
            with self.subTest(seconds=seconds):
                self.assertEqual(
                    format_duration(seconds),
                    expected,
                )

    def test_minute_forms(self):
        cases = {
            1: "1 минуту",
            2: "2 минуты",
            5: "5 минут",
            11: "11 минут",
            12: "12 минут",
            13: "13 минут",
            14: "14 минут",
            21: "21 минуту",
            22: "22 минуты",
            25: "25 минут",
        }

        for minutes, expected in cases.items():
            with self.subTest(minutes=minutes):
                self.assertEqual(
                    format_duration(minutes * 60),
                    expected,
                )

    def test_hour_forms(self):
        cases = {
            1: "1 час",
            2: "2 часа",
            5: "5 часов",
            11: "11 часов",
            12: "12 часов",
            13: "13 часов",
            14: "14 часов",
            21: "21 час",
            22: "22 часа",
            24: "24 часа",
        }

        for hours, expected in cases.items():
            with self.subTest(hours=hours):
                self.assertEqual(
                    format_duration(hours * 3600),
                    expected,
                )

    def test_invalid_duration(self):
        for seconds in (-1, 0, 86401):
            with self.subTest(seconds=seconds):
                with self.assertRaises(DurationError):
                    format_duration(seconds)
