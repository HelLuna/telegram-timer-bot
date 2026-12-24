import unittest
from unittest.mock import patch

from bot.config import ConfigError, load_token


class ConfigTests(unittest.TestCase):
    @patch("bot.config.dotenv_values")
    def test_valid_token(self, read_env):
        token = "123456789:" + "A" * 35

        read_env.return_value = {"BOT_TOKEN": token}

        self.assertEqual(load_token(), token)

    @patch("bot.config.dotenv_values")
    def test_missing_token(self, read_env):
        for config in (
            {},
            {"BOT_TOKEN": None},
            {"BOT_TOKEN": ""},
        ):
            with self.subTest(config=config):
                read_env.return_value = config

                with self.assertRaises(ConfigError):
                    load_token()

    @patch("bot.config.dotenv_values")
    def test_invalid_token(self, read_env):
        invalid_tokens = (
            "invalid",
            "123456",
            "123:",
            ":abcdef",
            "abc:abcdef",
            "123:abc def",
            "123:abc:xyz",
            "0:abcdef",
            "123:abc!",
        )

        for token in invalid_tokens:
            with self.subTest(token=token):
                read_env.return_value = {"BOT_TOKEN": token}

                with self.assertRaises(ConfigError) as context:
                    load_token()

                self.assertNotIn(token, str(context.exception))

    @patch("bot.config.dotenv_values")
    def test_file_read_error(self, read_env):
        read_env.side_effect = OSError("Read error")

        with self.assertRaises(ConfigError):
            load_token()
