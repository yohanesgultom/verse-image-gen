"""Unit tests for verse_image_gen.bible (fetching + parsing alkitab.mobi)."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from verse_image_gen import bible
from verse_image_gen.bible import (
    FAVORITE_VERSES,
    build_url,
    fetch_html,
    fetch_verse,
    format_reference,
    parse,
    random_slug,
)

# Minimal alkitab.mobi-shaped passage page: a dashed reference span plus two
# verse paragraphs (the second one carrying a leading cross-reference).
SAMPLE_HTML = """<html><head><title>Alkitab Mobile SABDA</title></head><body>
<span class="style3">Daftar Ayat</span>
<span class="style3"><a href="https://alkitab.mobi/tb/Yohanes/">Yohanes</a> <a href="https://alkitab.mobi/tb/Yohanes/3/">3</a>:16</span>
<p><span class="style1"><span class="reftext"><a href="#1">16</a></span>Karena begitu besar kasih Allah akan dunia ini,</span></p>
<p><span class="style1"><span class="reftext"><a href="#2">16b</a></span>(1-2) sehingga Ia mengaruniakan Anak-Nya yang tunggal.</span></p>
</body></html>"""

SAMPLE_TITLE_HTML = """<html><head><title>Yohanes 3:16 - Terjemahan Baru</title></head><body>
<p><span class="style1"><span class="reftext"><a href="#1">16</a></span>Karena begitu besar kasih Allah.</span></p>
</body></html>"""

SAMPLE_TEXT = (
    "Karena begitu besar kasih Allah akan dunia ini, "
    "sehingga Ia mengaruniakan Anak-Nya yang tunggal."
)


class FakeResponse:
    """Context-manager stand-in for an http.client.HTTPResponse."""

    def __init__(self, body: bytes = b"<html>ok</html>"):
        self._body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self._body


class BuildUrlTests(unittest.TestCase):
    def test_builds_passage_url_from_slug(self):
        self.assertEqual(
            build_url("yohanes+3:16"),
            "https://alkitab.mobi/tb/passage/yohanes+3:16",
        )


class FormatReferenceTests(unittest.TestCase):
    def test_capitalises_book_name(self):
        self.assertEqual(format_reference("yohanes+3:16"), "Yohanes 3:16")

    def test_numbered_book_keeps_prefix(self):
        self.assertEqual(format_reference("1+raja-raja+2:3"), "1 Raja-raja 2:3")

    def test_collapses_whitespace(self):
        self.assertEqual(format_reference("  mazmur   23:1 "), "Mazmur 23:1")


class FavoriteVersesFileTests(unittest.TestCase):
    def test_bundled_file_is_loaded(self):
        self.assertEqual(bible.FAVORITE_VERSES_PATH.name, "favorite_verses.txt")
        self.assertTrue(bible.FAVORITE_VERSES_PATH.is_file())
        self.assertIn("Yohanes 3:16", bible._FAVORITE_VERSES)
        self.assertGreater(len(bible._FAVORITE_VERSES), 100)

    def test_loaded_entries_have_no_blanks_comments_or_duplicates(self):
        self.assertEqual(len(bible._FAVORITE_VERSES), len(set(bible._FAVORITE_VERSES)))
        for line in bible._FAVORITE_VERSES:
            self.assertTrue(line)
            self.assertFalse(line.startswith("#"))
            self.assertEqual(line, " ".join(line.split()))

    def test_favorite_verses_string_matches_loaded_entries(self):
        self.assertEqual(FAVORITE_VERSES.splitlines(), list(bible._FAVORITE_VERSES))

    def test_loader_skips_comments_blanks_and_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "favorite_verses.txt"
            path.write_text(
                "# a comment\n"
                "\n"
                "Yohanes 3:16\n"
                "  Mazmur   23:1  \n"
                "Yohanes 3:16\n"
                "   # indented comment\n",
                encoding="utf-8",
            )
            self.assertEqual(
                bible._load_favorite_verses(path),
                ("Yohanes 3:16", "Mazmur 23:1"),
            )

    def test_loader_missing_file_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(RuntimeError) as ctx:
                bible._load_favorite_verses(Path(tmp) / "missing.txt")
        self.assertIn("not found", str(ctx.exception))

    def test_loader_with_no_usable_lines_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "favorite_verses.txt"
            path.write_text("# only a comment\n\n", encoding="utf-8")
            with self.assertRaises(RuntimeError) as ctx:
                bible._load_favorite_verses(path)
        self.assertIn("no favorite verses", str(ctx.exception))


class RandomSlugTests(unittest.TestCase):
    def test_slug_comes_from_favourites(self):
        slug = random_slug()
        self.assertNotIn(" ", slug)
        self.assertEqual(slug, slug.lower())
        self.assertIn("+", slug)
        self.assertIn(format_reference(slug), FAVORITE_VERSES.splitlines())

    def test_random_choice_is_used(self):
        with mock.patch.object(bible.random, "choice", return_value="Mazmur 23:1") as choice:
            self.assertEqual(random_slug(), "mazmur+23:1")
        choice.assert_called_once_with(bible._FAVORITE_VERSES)


class ParseTests(unittest.TestCase):
    def test_extracts_reference_and_joined_verses(self):
        reference, text = parse(SAMPLE_HTML)
        self.assertEqual(reference, "Yohanes 3:16")
        self.assertEqual(text, SAMPLE_TEXT)

    def test_strips_leading_cross_references(self):
        _, text = parse(SAMPLE_HTML)
        self.assertNotIn("(1-2)", text)

    def test_falls_back_to_title_reference(self):
        reference, text = parse(SAMPLE_TITLE_HTML)
        self.assertEqual(reference, "Yohanes 3:16")
        self.assertEqual(text, "Karena begitu besar kasih Allah.")

    def test_empty_html_returns_empty_strings(self):
        self.assertEqual(parse(""), ("", ""))
        self.assertEqual(parse("<html><body>nothing</body></html>"), ("", ""))


class SslContextTests(unittest.TestCase):
    def test_verify_true_uses_default_context(self):
        self.assertIsNone(bible._ssl_context(True))

    def test_verify_false_uses_unverified_context(self):
        self.assertIsNotNone(bible._ssl_context(False))

    def test_env_var_enables_verification(self):
        with mock.patch.dict(os.environ, {"VERSE_SSL_VERIFY": "1"}):
            self.assertIsNone(bible._ssl_context(None))

    def test_env_var_defaults_to_unverified(self):
        with mock.patch.dict(os.environ, {"VERSE_SSL_VERIFY": "0"}):
            self.assertIsNotNone(bible._ssl_context(None))


class FetchHtmlTests(unittest.TestCase):
    def test_returns_decoded_body_and_sends_headers(self):
        with mock.patch("urllib.request.urlopen", return_value=FakeResponse()) as urlopen:
            self.assertEqual(fetch_html("https://example.test/x"), "<html>ok</html>")
        request = urlopen.call_args[0][0]
        self.assertEqual(request.get_full_url(), "https://example.test/x")
        self.assertEqual(request.get_header("User-agent"), bible.HEADERS["User-Agent"])

    def test_retries_transient_failures(self):
        with mock.patch(
            "urllib.request.urlopen",
            side_effect=[OSError("blip"), FakeResponse()],
        ), mock.patch.object(bible.time, "sleep") as sleep:
            self.assertEqual(fetch_html("https://example.test/x", attempts=2), "<html>ok</html>")
        sleep.assert_called_once_with(3)

    def test_raises_last_error_after_all_attempts(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("down")), \
                mock.patch.object(bible.time, "sleep") as sleep:
            with self.assertRaises(OSError):
                fetch_html("https://example.test/x", attempts=2)
        sleep.assert_called_once_with(3)


class FetchVerseTests(unittest.TestCase):
    def test_returns_reference_from_slug_and_parsed_text(self):
        with mock.patch.object(bible, "fetch_html", return_value=SAMPLE_HTML) as fetch:
            reference, text = fetch_verse("yohanes+3:16", attempts=1)
        self.assertEqual(reference, "Yohanes 3:16")
        self.assertEqual(text, SAMPLE_TEXT)
        fetch.assert_called_once_with(
            build_url("yohanes+3:16"), attempts=1, timeout=30, verify_ssl=None
        )

    def test_random_slug_used_when_none_given(self):
        with mock.patch.object(bible, "random_slug", return_value="yohanes+3:16"), \
                mock.patch.object(bible, "fetch_html", return_value=SAMPLE_HTML):
            reference, _ = fetch_verse(attempts=1)
        self.assertEqual(reference, "Yohanes 3:16")

    def test_retries_with_backoff_then_succeeds(self):
        with mock.patch.object(
            bible, "fetch_html", side_effect=[OSError("blip"), SAMPLE_HTML]
        ), mock.patch.object(bible.time, "sleep") as sleep:
            _, text = fetch_verse("yohanes+3:16", attempts=2)
        self.assertEqual(text, SAMPLE_TEXT)
        sleep.assert_called_once_with(2)

    def test_empty_verse_text_fails_after_all_attempts(self):
        with mock.patch.object(bible, "fetch_html", return_value="<html></html>"), \
                mock.patch.object(bible.time, "sleep"):
            with self.assertRaises(RuntimeError) as ctx:
                fetch_verse("yohanes+3:16", attempts=2)
        self.assertIn("failed after 2 attempts", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
