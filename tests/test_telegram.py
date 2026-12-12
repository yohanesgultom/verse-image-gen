"""Unit tests for verse_image_gen.telegram (bot token, message + photo)."""

import io
import json
import os
import subprocess
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from verse_image_gen import telegram
from verse_image_gen.telegram import bot_token, send_message, send_photo

VALID_TOKEN = "123456789:" + "A" * 35


class FakeJsonResponse:
    def __init__(self, payload):
        self._body = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self._body


def http_error(code, body=b'{"ok":false}'):
    return urllib.error.HTTPError(
        "https://api.telegram.org/test", code, "error", hdrs=None, fp=io.BytesIO(body)
    )


class BotTokenTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.tmp = Path(self._tmpdir.name)
        # Point ./ .env and ~/.env lookups at the empty temp dir so the real
        # home/working directory can never leak a token into a test.
        patchers = [
            mock.patch.object(telegram.Path, "cwd", return_value=self.tmp),
            mock.patch.object(telegram.Path, "home", return_value=self.tmp),
        ]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)

    def write_env(self, content, name=".env"):
        path = self.tmp / name
        path.write_text(content, encoding="utf-8")
        return path

    def test_token_from_environment(self):
        with mock.patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": VALID_TOKEN}, clear=True):
            self.assertEqual(bot_token(), VALID_TOKEN)

    def test_quoted_token_from_environment(self):
        quoted = f"'{VALID_TOKEN}'"
        with mock.patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": quoted}, clear=True):
            self.assertEqual(bot_token(), VALID_TOKEN)

    def test_token_from_explicit_env_file(self):
        env_file = self.write_env(f"# comment\nTELEGRAM_BOT_TOKEN={VALID_TOKEN}\n", "bot.env")
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(bot_token(env_file), VALID_TOKEN)

    def test_token_from_env_file_named_by_env_var(self):
        env_file = self.write_env(f'TELEGRAM_BOT_TOKEN="{VALID_TOKEN}"\n', "bot.env")
        with mock.patch.dict(
            os.environ, {"VERSE_IMAGE_ENV_FILE": str(env_file)}, clear=True
        ):
            self.assertEqual(bot_token(), VALID_TOKEN)

    def test_token_from_cwd_dotenv(self):
        self.write_env(f"TELEGRAM_BOT_TOKEN={VALID_TOKEN}\n")
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(bot_token(), VALID_TOKEN)

    def test_placeholder_in_file_is_never_used(self):
        env_file = self.write_env("TELEGRAM_BOT_TOKEN=***\n", "bot.env")
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                bot_token(env_file)

    def test_invalid_env_token_falls_through_to_file(self):
        env_file = self.write_env(f"TELEGRAM_BOT_TOKEN={VALID_TOKEN}\n", "bot.env")
        with mock.patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "***"}, clear=True):
            self.assertEqual(bot_token(env_file), VALID_TOKEN)

    def test_missing_token_everywhere_raises(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError) as ctx:
                bot_token()
        self.assertIn("TELEGRAM_BOT_TOKEN is not set", str(ctx.exception))


class SendMessageTests(unittest.TestCase):
    def test_returns_message_id_and_posts_payload(self):
        fake = FakeJsonResponse({"ok": True, "result": {"message_id": 42}})
        with mock.patch("urllib.request.urlopen", return_value=fake) as urlopen:
            result = send_message("*Ref*\ntext", 123, token=VALID_TOKEN)
        self.assertEqual(result, "42")
        request = urlopen.call_args[0][0]
        self.assertIn("/sendMessage", request.get_full_url())
        payload = json.loads(request.data.decode("utf-8"))
        self.assertEqual(
            payload,
            {"chat_id": "123", "text": "*Ref*\ntext", "parse_mode": "Markdown"},
        )

    def test_parse_mode_omitted_when_none(self):
        fake = FakeJsonResponse({"ok": True, "result": {"message_id": 1}})
        with mock.patch("urllib.request.urlopen", return_value=fake) as urlopen:
            send_message("text", "9", token=VALID_TOKEN, parse_mode=None)
        payload = json.loads(urlopen.call_args[0][0].data.decode("utf-8"))
        self.assertNotIn("parse_mode", payload)

    def test_markdown_400_retries_as_plain_text(self):
        bad = http_error(400, b'{"ok":false,"description":"cant parse entities"}')
        ok = FakeJsonResponse({"ok": True, "result": {"message_id": 7}})
        with mock.patch("urllib.request.urlopen", side_effect=[bad, ok]) as urlopen, \
                mock.patch.object(telegram.time, "sleep") as sleep:
            self.assertEqual(send_message("*Ref*\ntext", 123, token=VALID_TOKEN), "7")
        self.assertEqual(urlopen.call_count, 2)
        second = json.loads(urlopen.call_args_list[1][0][0].data.decode("utf-8"))
        self.assertNotIn("parse_mode", second)
        sleep.assert_not_called()

    def test_gives_up_after_attempts_with_request_error(self):
        with mock.patch(
            "urllib.request.urlopen", side_effect=urllib.error.URLError("no route")
        ), mock.patch.object(telegram.time, "sleep") as sleep:
            with self.assertRaises(RuntimeError) as ctx:
                send_message("text", 123, token=VALID_TOKEN, attempts=2)
        self.assertIn("failed after 2 attempts", str(ctx.exception))
        sleep.assert_called_once()

    def test_http_500_is_reported_after_attempts(self):
        with mock.patch(
            "urllib.request.urlopen",
            side_effect=[http_error(500), http_error(500)],
        ), mock.patch.object(telegram.time, "sleep"):
            with self.assertRaises(RuntimeError) as ctx:
                send_message("text", 123, token=VALID_TOKEN, attempts=2)
        self.assertIn("http=500", str(ctx.exception))

    def test_token_is_looked_up_when_not_passed(self):
        fake = FakeJsonResponse({"ok": True, "result": {"message_id": 3}})
        with mock.patch.object(telegram, "bot_token", return_value=VALID_TOKEN) as lookup, \
                mock.patch("urllib.request.urlopen", return_value=fake) as urlopen:
            send_message("text", 123)
        lookup.assert_called_once_with()
        self.assertIn(VALID_TOKEN, urlopen.call_args[0][0].get_full_url())


class SendPhotoTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.photo = Path(self._tmpdir.name) / "card.jpg"
        self.photo.write_bytes(b"\xff\xd8fake-jpeg")

    def completed(self, stdout):
        return subprocess.CompletedProcess([], returncode=0, stdout=stdout, stderr="")

    def test_uploads_via_curl_and_returns_message_id(self):
        ok = self.completed('{"ok":true,"result":{"message_id":99}}\n200')
        with mock.patch.object(telegram.subprocess, "run", return_value=ok) as run:
            self.assertEqual(send_photo(self.photo, 123, token=VALID_TOKEN), "99")
        cmd = run.call_args[0][0]
        self.assertEqual(cmd[0], "curl")
        self.assertIn("chat_id=123", cmd)
        self.assertIn(f"photo=@{self.photo}", cmd)
        self.assertTrue(cmd[-1].endswith("/sendPhoto"))
        self.assertIn(VALID_TOKEN, cmd[-1])

    def test_missing_message_id_returns_question_mark(self):
        ok = self.completed('{"ok":true,"result":{}}\n200')
        with mock.patch.object(telegram.subprocess, "run", return_value=ok):
            self.assertEqual(send_photo(self.photo, 123, token=VALID_TOKEN), "?")

    def test_missing_file_fails_before_curl(self):
        with mock.patch.object(telegram.subprocess, "run") as run:
            with self.assertRaises(FileNotFoundError):
                send_photo(Path(self._tmpdir.name) / "nope.jpg", 123, token=VALID_TOKEN)
        run.assert_not_called()

    def test_retries_then_raises_on_http_error(self):
        fail = self.completed('{"ok":false}\n500')
        with mock.patch.object(
            telegram.subprocess, "run", return_value=fail
        ) as run, mock.patch.object(telegram.time, "sleep") as sleep:
            with self.assertRaises(RuntimeError) as ctx:
                send_photo(self.photo, 123, token=VALID_TOKEN, attempts=2)
        self.assertIn("http=500", str(ctx.exception))
        self.assertEqual(run.call_count, 2)
        sleep.assert_called_once()


if __name__ == "__main__":
    unittest.main()
