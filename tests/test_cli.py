"""Unit tests for verse_image_gen.cli — the logic behind all three scripts.

Network fetches, rendering and Telegram delivery are mocked at the cli
module boundary, so these tests exercise argument handling and output
formatting only.
"""

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from verse_image_gen import cli


def run_main(main, argv):
    """Call a cli main, returning (exit_code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class SlugTests(unittest.TestCase):
    def test_spaces_become_plus_and_lowercased(self):
        self.assertEqual(cli._slug("Yohanes 3:16"), "yohanes+3:16")
        self.assertEqual(cli._slug("  Matius   5:14-16 "), "matius+5:14-16")

    def test_existing_slug_is_unchanged(self):
        self.assertEqual(cli._slug("yohanes+3:16"), "yohanes+3:16")


class ChatIdTests(unittest.TestCase):
    def test_explicit_value_wins(self):
        with mock.patch.dict(os.environ, {"VERSE_IMAGE_CHAT_ID": "999"}):
            self.assertEqual(cli._chat_id("123"), "123")

    def test_env_var_is_fallback(self):
        with mock.patch.dict(os.environ, {"VERSE_IMAGE_CHAT_ID": "@channel"}):
            self.assertEqual(cli._chat_id(None), "@channel")

    def test_missing_chat_id_exits(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(SystemExit):
                cli._chat_id(None)


class FirstTwoLinesTests(unittest.TestCase):
    def test_first_line_is_reference_rest_is_verse(self):
        self.assertEqual(
            cli._first_two_lines("Mazmur 23:1\nTUHAN adalah gembalaku\ntakkan kekurangan aku."),
            ("Mazmur 23:1", "TUHAN adalah gembalaku takkan kekurangan aku."),
        )

    def test_blank_lines_are_skipped(self):
        self.assertEqual(cli._first_two_lines("\nRef\n\nverse\n"), ("Ref", "verse"))

    def test_fewer_than_two_lines_exits(self):
        for text in ("only one line", "", "\n\n"):
            with self.subTest(text=text), self.assertRaises(SystemExit):
                cli._first_two_lines(text)


class PruneTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.dir = Path(self._tmpdir.name)

    def make_file(self, name, mtime):
        path = self.dir / name
        path.write_bytes(b"x")
        os.utime(path, (mtime, mtime))
        return path

    def test_keeps_only_newest_n_verse_jpgs(self):
        old = self.make_file("verse-a.jpg", 1000)
        mid = self.make_file("verse-b.jpg", 2000)
        new = self.make_file("verse-c.jpg", 3000)
        other = self.make_file("notes.txt", 500)
        cli._prune(self.dir, keep=2)
        self.assertFalse(old.exists())
        self.assertTrue(mid.exists())
        self.assertTrue(new.exists())
        self.assertTrue(other.exists())

    def test_keep_zero_deletes_all_verse_jpgs(self):
        self.make_file("verse-a.jpg", 1000)
        keep = self.make_file("photo.png", 1000)
        cli._prune(self.dir, keep=0)
        self.assertEqual(list(self.dir.glob("verse-*.jpg")), [])
        self.assertTrue(keep.exists())


class RandomBibleVerseMainTests(unittest.TestCase):
    def setUp(self):
        self.fetch = mock.patch.object(
            cli, "fetch_verse", return_value=("Yohanes 3:16", "Karena begitu besar.")
        ).start()
        self.addCleanup(mock.patch.stopall)

    def test_prints_markdown_by_default_and_fetches_random(self):
        code, out, _ = run_main(cli.main_random_bible_verse, [])
        self.assertEqual(code, 0)
        self.assertEqual(out, "*Yohanes 3:16*\n> Karena begitu besar.\n")
        self.fetch.assert_called_once_with(None, attempts=5, timeout=30, verify_ssl=False)

    def test_specific_reference_is_slugified(self):
        run_main(cli.main_random_bible_verse, ["Yohanes 3:16"])
        self.assertEqual(self.fetch.call_args[0][0], "yohanes+3:16")

    def test_fetch_options_are_passed_through(self):
        run_main(
            cli.main_random_bible_verse,
            ["yohanes+3:16", "--attempts", "2", "--timeout", "9", "--verify-ssl"],
        )
        self.fetch.assert_called_once_with(
            "yohanes+3:16", attempts=2, timeout=9, verify_ssl=True
        )

    def test_json_output(self):
        code, out, _ = run_main(cli.main_random_bible_verse, ["--json"])
        self.assertEqual(code, 0)
        self.assertEqual(
            json.loads(out), {"reference": "Yohanes 3:16", "text": "Karena begitu besar."}
        )

    def test_send_delivers_text_message(self):
        with mock.patch.object(cli, "bot_token", return_value="tok") as token, \
                mock.patch.object(cli, "send_message", return_value="42") as send:
            code, out, err = run_main(
                cli.main_random_bible_verse,
                ["--send", "--chat-id", "123", "--env-file", "bot.env"],
            )
        self.assertEqual(code, 0)
        self.assertIn("*Yohanes 3:16*", out)
        token.assert_called_once_with("bot.env")
        send.assert_called_once_with("*Yohanes 3:16*\nKarena begitu besar.", "123", token="tok")
        self.assertIn("sent message_id=42", err)

    def test_send_without_chat_id_exits(self):
        with mock.patch.object(cli, "bot_token", return_value="tok"), \
                mock.patch.dict(os.environ, {}, clear=True):
            with redirect_stdout(io.StringIO()):
                with self.assertRaises(SystemExit):
                    cli.main_random_bible_verse(["--send"])


class QuoteImageMainTests(unittest.TestCase):
    def setUp(self):
        self.render = mock.patch.object(
            cli, "render_quote", return_value=Path("out.jpg")
        ).start()
        self.addCleanup(mock.patch.stopall)

    def test_positional_reference_and_verse(self):
        code, out, _ = run_main(
            cli.main_quote_image,
            [
                "John 13:7", "some text", "-o", "card.jpg",
                "--width", "100", "--height", "200", "--scale", "1",
                "--attribution", "- Jesus", "--bg", "#E6CDCC", "--quality", "70",
            ],
        )
        self.assertEqual(code, 0)
        self.assertEqual(out, "out.jpg\n")
        self.render.assert_called_once_with(
            "John 13:7", "some text", "card.jpg", 100, 200, "- Jesus", 1, "#E6CDCC", 70
        )

    def test_reads_two_lines_from_stdin_with_dash(self):
        stdin = io.StringIO("Mazmur 23:1\nTUHAN adalah gembalaku.\n")
        with mock.patch.object(sys, "stdin", stdin):
            code, _, _ = run_main(cli.main_quote_image, ["-", "-o", "card.jpg"])
        self.assertEqual(code, 0)
        self.assertEqual(self.render.call_args[0][:2], ("Mazmur 23:1", "TUHAN adalah gembalaku."))

    def test_reads_two_lines_from_stdin_flag(self):
        stdin = io.StringIO("Ref 1:1\nverse text\n")
        with mock.patch.object(sys, "stdin", stdin):
            run_main(cli.main_quote_image, ["--stdin", "-o", "card.jpg"])
        self.assertEqual(self.render.call_args[0][:2], ("Ref 1:1", "verse text"))

    def test_reads_two_lines_from_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            verse_file = Path(tmp) / "verse.txt"
            verse_file.write_text("Ref 1:1\nfirst line\nsecond line\n", encoding="utf-8")
            run_main(cli.main_quote_image, ["--file", str(verse_file), "-o", "card.jpg"])
        self.assertEqual(self.render.call_args[0][:2], ("Ref 1:1", "first line second line"))

    def test_no_input_is_an_argparse_error(self):
        with self.assertRaises(SystemExit) as ctx:
            run_main(cli.main_quote_image, [])
        self.assertEqual(ctx.exception.code, 2)
        self.render.assert_not_called()

    def test_stdin_with_one_line_exits(self):
        with mock.patch.object(sys, "stdin", io.StringIO("only one line\n")):
            with self.assertRaises(SystemExit):
                with redirect_stdout(io.StringIO()):
                    cli.main_quote_image(["-"])


class VerseImageMainTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.tmp = Path(self._tmpdir.name)

        def fake_render(ref, text, out, *args, **kwargs):
            out = Path(out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(b"fake-jpeg")
            return out

        self.fetch = mock.patch.object(
            cli, "fetch_verse", return_value=("Yohanes 3:16", "Karena begitu besar.")
        ).start()
        self.render = mock.patch.object(cli, "render_quote", side_effect=fake_render).start()
        self.addCleanup(mock.patch.stopall)

    def test_prints_media_line_with_timestamped_default_name(self):
        code, out, _ = run_main(cli.main_verse_image, ["--out-dir", str(self.tmp)])
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("MEDIA:"))
        written = Path(out.strip().removeprefix("MEDIA:"))
        self.assertTrue(written.is_file())
        self.assertRegex(written.name, r"^verse-\d{8}-\d{6}\.jpg$")
        self.assertEqual(written.parent, self.tmp)
        self.fetch.assert_called_once_with(None, attempts=5, timeout=30, verify_ssl=False)

    def test_specific_reference_and_exact_out_path(self):
        target = self.tmp / "card.jpg"
        code, out, _ = run_main(
            cli.main_verse_image,
            ["Yohanes 3:16", "--out-dir", str(self.tmp), "--out", str(target),
             "--width", "100", "--height", "200", "--scale", "1",
             "--bg", "#E6CDCC", "--quality", "70"],
        )
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), f"MEDIA:{target.resolve()}")
        self.assertEqual(self.fetch.call_args[0][0], "yohanes+3:16")
        self.assertEqual(
            self.render.call_args[0],
            ("Yohanes 3:16", "Karena begitu besar.", target, 100, 200, None, 1, "#E6CDCC", 70),
        )

    def test_creates_missing_out_dir(self):
        nested = self.tmp / "new" / "dir"
        code, _, _ = run_main(cli.main_verse_image, ["--out-dir", str(nested)])
        self.assertEqual(code, 0)
        self.assertTrue(nested.is_dir())

    def test_send_uploads_photo_and_prints_nothing_to_stdout(self):
        target = self.tmp / "card.jpg"
        with mock.patch.object(cli, "bot_token", return_value="tok") as token, \
                mock.patch.object(cli, "send_photo", return_value="7") as send:
            code, out, err = run_main(
                cli.main_verse_image,
                ["--out-dir", str(self.tmp), "--out", str(target),
                 "--send", "--chat-id", "123"],
            )
        self.assertEqual(code, 0)
        self.assertEqual(out, "")
        self.assertIn("sent card.jpg message_id=7", err)
        token.assert_called_once_with(None)
        send.assert_called_once_with(target, "123", token="tok")

    def test_prunes_out_dir_to_keep_newest(self):
        for i, mtime in enumerate((1000, 2000, 3000)):
            old = self.tmp / f"verse-old{i}.jpg"
            old.write_bytes(b"old")
            os.utime(old, (mtime, mtime))
        code, out, _ = run_main(
            cli.main_verse_image, ["--out-dir", str(self.tmp), "--keep", "1"]
        )
        self.assertEqual(code, 0)
        remaining = list(self.tmp.glob("verse-*.jpg"))
        self.assertEqual(len(remaining), 1)
        self.assertEqual(remaining[0], Path(out.strip().removeprefix("MEDIA:")))


if __name__ == "__main__":
    unittest.main()
