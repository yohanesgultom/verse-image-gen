"""Unit tests for verse_image_gen.render (quote-card rendering)."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from verse_image_gen import render
from verse_image_gen.render import (
    BG_COLORS,
    BODY_FONT,
    REF_FONT,
    _font,
    hex_rgb,
    pick_background,
    render_quote,
    smart_quotes,
    wrap_text,
)


class HexRgbTests(unittest.TestCase):
    def test_parses_hash_prefixed_colour(self):
        self.assertEqual(hex_rgb("#E7E4DF"), (231, 228, 223))

    def test_parses_bare_colour_and_whitespace(self):
        self.assertEqual(hex_rgb("  e6cdcc "), (230, 205, 204))

    def test_rejects_wrong_length(self):
        for value in ("#12345", "#1234567", ""):
            with self.subTest(value=value), self.assertRaises(ValueError):
                hex_rgb(value)

    def test_rejects_non_hex_digits(self):
        with self.assertRaises(ValueError):
            hex_rgb("#GGGGGG")


class PickBackgroundTests(unittest.TestCase):
    def test_explicit_colour_wins(self):
        self.assertEqual(pick_background("#D7CCE6"), (215, 204, 230))

    def test_random_pick_comes_from_palette(self):
        palette = {hex_rgb(colour) for colour in BG_COLORS}
        for _ in range(20):
            self.assertIn(pick_background(), palette)

    def test_random_pick_uses_random_choice_over_palette(self):
        with mock.patch.object(render.random, "choice", return_value="#E6CDCC") as choice:
            self.assertEqual(pick_background(None), (230, 205, 204))
        choice.assert_called_once_with(BG_COLORS)


class SmartQuotesTests(unittest.TestCase):
    def test_apostrophes_become_typographic(self):
        self.assertEqual(smart_quotes("don't"), "don’t")

    def test_double_quotes_are_paired(self):
        self.assertEqual(smart_quotes('say "hi" now'), "say “hi” now")

    def test_text_without_quotes_is_unchanged(self):
        self.assertEqual(smart_quotes("plain text."), "plain text.")


class FontAndWrapTests(unittest.TestCase):
    def test_bundled_font_loads(self):
        self.assertTrue(REF_FONT.is_file())
        font = _font(REF_FONT, 40, 700)
        self.assertGreater(font.getlength("Mazmur 23:1"), 0)

    def test_short_text_stays_on_one_line(self):
        font = _font(BODY_FONT, 40, 400)
        self.assertEqual(wrap_text("short text", font, 10_000), ["short text"])

    def test_long_text_wraps_within_max_width(self):
        font = _font(BODY_FONT, 40, 400)
        text = " ".join(["word"] * 40)
        lines = wrap_text(text, font, 200)
        self.assertGreater(len(lines), 1)
        for line in lines:
            self.assertLessEqual(font.getlength(line), 200)

    def test_explicit_newlines_are_respected(self):
        font = _font(BODY_FONT, 40, 400)
        self.assertEqual(wrap_text("a b\nc d", font, 10_000), ["a b", "c d"])
        self.assertEqual(wrap_text("a\n\nb", font, 10_000), ["a", "", "b"])

    def test_empty_text_is_one_empty_line(self):
        font = _font(BODY_FONT, 40, 400)
        self.assertEqual(wrap_text("", font, 200), [""])


class RenderQuoteTests(unittest.TestCase):
    """Render at a small size so the tests stay fast."""

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.tmp = Path(self._tmpdir.name)

    def render_small(self, name="card.jpg", **kwargs):
        kwargs.setdefault("width", 184)
        kwargs.setdefault("height", 276)
        kwargs.setdefault("supersample", 1)
        kwargs.setdefault("bg", "#E6CDCC")
        return render_quote("Mazmur 23:1", "TUHAN adalah gembalaku.", self.tmp / name, **kwargs)

    def test_writes_jpeg_of_requested_size_and_returns_path(self):
        out = self.render_small()
        self.assertEqual(out, self.tmp / "card.jpg")
        self.assertTrue(out.is_file())
        self.assertEqual(out.read_bytes()[:2], b"\xff\xd8")  # JPEG magic
        with Image.open(out) as img:
            self.assertEqual(img.size, (184, 276))
            self.assertEqual(img.format, "JPEG")

    def test_non_jpeg_extension_writes_png(self):
        out = self.render_small("card.png")
        with Image.open(out) as img:
            self.assertEqual(img.format, "PNG")
            self.assertEqual(img.size, (184, 276))

    def test_creates_missing_parent_directories(self):
        out = self.render_small("nested/deeper/card.jpg")
        self.assertTrue(out.is_file())

    def test_attribution_and_long_verse_still_render(self):
        out = render_quote(
            "Yohanes 3:16",
            " ".join(["Karena begitu besar kasih Allah akan dunia ini"] * 10),
            self.tmp / "long.jpg",
            width=184,
            height=276,
            attribution="- Yesus",
            supersample=1,
        )
        with Image.open(out) as img:
            self.assertEqual(img.size, (184, 276))


if __name__ == "__main__":
    unittest.main()
