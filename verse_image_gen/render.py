#!/usr/bin/env python3
"""Render a verse reference + text as a paper-texture quote card.

The design: large Playfair Display reference over Lora body text, optically
centred on a portrait canvas, over a randomly picked cream/pastel background
with subtle paper grain and a faint vignette.
"""

from __future__ import annotations

import os
import random
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

_PACKAGE_FONTS = Path(__file__).resolve().parent / "fonts"
FONT_DIR = Path(os.environ.get("VERSE_FONT_DIR") or _PACKAGE_FONTS)
REF_FONT = FONT_DIR / "PlayfairDisplay.ttf"
BODY_FONT = FONT_DIR / "Lora.ttf"

# Background palette; one is chosen at random per render unless --bg is given.
BG_COLORS = [
    "#E7E4DF",  # warm cream
    "#E6CDCC",  # dusty rose
    "#E2E6CC",  # pale sage
    "#D0E6CC",  # soft green
    "#CCE6E2",  # pale aqua
    "#D7CCE6",  # muted lilac
    "#E6CCE0",  # pale plum
    "#FCFCFC",  # paper white
]
BG = (231, 228, 223)
REF_COLOR = (62, 42, 34)
BODY_COLOR = (84, 78, 71)

MAX_JPEG_BYTES = int(os.environ.get("VERSE_MAX_JPEG_BYTES", "50000"))


def hex_rgb(value: str) -> tuple[int, int, int]:
    """'#E7E4DF' or 'E7E4DF' -> (231, 228, 223)."""
    digits = value.strip().lstrip("#")
    if len(digits) != 6:
        raise ValueError(f"expected a 6-digit hex colour, got {value!r}")
    return tuple(int(digits[i:i + 2], 16) for i in (0, 2, 4))


def pick_background(colour: str | None = None) -> tuple[int, int, int]:
    """Explicit hex colour, or a random pick from :data:`BG_COLORS`."""
    return hex_rgb(colour) if colour else hex_rgb(random.choice(BG_COLORS))


def _font(path: Path, size: int, weight: int) -> ImageFont.FreeTypeFont:
    """Load a variable font at a specific weight, with graceful fallbacks."""
    fallbacks = (
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"),
        Path("/Library/Fonts/Supplemental/Times New Roman.ttf"),
        Path("C:/Windows/Fonts/times.ttf"),
    )
    for candidate in (path, *fallbacks):
        if candidate.exists():
            font = ImageFont.truetype(str(candidate), size)
            try:
                font.set_variation_by_axes([weight])
            except Exception:  # noqa: BLE001 - static font, use as-is
                try:
                    font.set_variation_by_name("Bold" if weight >= 600 else "Regular")
                except Exception:  # noqa: BLE001
                    pass
            return font
    raise FileNotFoundError(
        f"No usable serif font found (looked for {path} and system fallbacks); "
        "set VERSE_FONT_DIR to a directory containing PlayfairDisplay.ttf and Lora.ttf"
    )


def _texture(base: Image.Image, bg: tuple[int, int, int] | None = None) -> Image.Image:
    """Apply paper grain, specks, mottling and a faint vignette to ``base``."""
    width, height = base.size
    bg = bg or base.getpixel((0, 0))
    # Speck and vignette shades follow the paper colour so no tint is imposed.
    speck_rgb = tuple(max(0, int(c * 0.92)) for c in bg)
    shade_rgb = tuple(max(0, int(c * 0.88)) for c in bg)

    # Fine, slightly clumped grain: noise generated larger, then averaged down.
    hi = Image.effect_noise((int(width * 1.4), int(height * 1.4)), 20).convert("L")
    noise = hi.resize((width, height), Image.BILINEAR)
    noise = Image.blend(Image.new("L", (width, height), 128), noise, 0.90)
    grain = ImageChops.add(base, Image.merge("RGB", (noise, noise, noise)), scale=1.0, offset=-128)
    base = Image.blend(base, grain, 0.45)

    # Sparse fibre specks: thresholded noise, softened a touch.
    specks = Image.effect_noise((width, height), 30).convert("L")
    specks = specks.point(lambda v: 0 if v > 100 else 255).filter(ImageFilter.GaussianBlur(0.5))
    dark = Image.new("RGB", (width, height), speck_rgb)
    base = Image.composite(dark, base, specks.point(lambda v: int(v * 0.06)))

    # Very light cloudy mottling: low-res noise blown up.
    small = Image.effect_noise((max(8, width // 24), max(8, height // 24)), 40).convert("L")
    small = small.resize((width, height), Image.BICUBIC).filter(ImageFilter.GaussianBlur(8))
    cloudy = Image.merge("RGB", (small, small, small))
    base = Image.blend(base, cloudy, 0.010)

    # Very subtle vignette (bilinear-degraded radial gradient, blurred).
    mask = Image.radial_gradient("L").resize((width, height), Image.BILINEAR)
    mask = mask.filter(ImageFilter.GaussianBlur(width / 12))
    shade = Image.new("RGB", (width, height), shade_rgb)
    base = Image.composite(shade, base, mask.point(lambda v: int(v * 0.16)))
    return base


def _paper(width: int, height: int, bg: tuple[int, int, int] | None = None) -> Image.Image:
    bg = bg or BG
    return _texture(Image.new("RGB", (width, height), bg), bg)


def smart_quotes(text: str) -> str:
    """Typographic apostrophes and paired double quotes."""
    text = text.replace("'", "\u2019")
    out, open_q = [], True
    for char in text:
        if char == '"':
            out.append("\u201c" if open_q else "\u201d")
            open_q = not open_q
        else:
            out.append(char)
    return "".join(out)


def wrap_text(text: str, font: ImageFont.FreeTypeFont, max_width: float) -> list[str]:
    """Greedy word wrap; respects explicit newlines."""
    lines: list[str] = []
    for paragraph in text.split("\n"):
        words = paragraph.split()
        if not words:
            lines.append("")
            continue
        current = words[0]
        for word in words[1:]:
            trial = f"{current} {word}"
            if font.getlength(trial) <= max_width:
                current = trial
            else:
                lines.append(current)
                current = word
        lines.append(current)
    return lines


def _save_jpeg(img: Image.Image, out: Path, quality: int = 78) -> None:
    """Save JPEG, stepping quality down until the file is small enough."""
    for q in range(max(50, quality), 49, -5):
        img.save(out, "JPEG", quality=q, optimize=True, subsampling=2, progressive=True)
        if out.stat().st_size <= MAX_JPEG_BYTES:
            return


def render_quote(
    reference: str,
    verse: str,
    out_path: str | os.PathLike = "quote.jpg",
    width: int = 736,
    height: int = 1104,
    attribution: str | None = None,
    supersample: int = 2,
    bg: str | None = None,
    quality: int = 78,
) -> Path:
    """Draw the quote card and save it; returns the written path.

    ``bg`` is a hex colour; when omitted a random entry from
    :data:`BG_COLORS` is used. ``supersample`` renders at N× then downsamples.
    """
    W, H = width * supersample, height * supersample
    bg_rgb = pick_background(bg)
    img = Image.new("RGB", (W, H), bg_rgb)

    verse_text = smart_quotes(verse.strip())
    if attribution:
        attr = attribution.strip()
        if attr and attr not in verse_text[-len(attr) - 2:]:
            verse_text = (
                f"{verse_text}  {attr}"
                if not verse_text.endswith((".", "!", "?", "\u201d", '"'))
                else f"{verse_text} {attr}"
            )

    gap = 0.042 * H
    margin_x = 0.095 * W
    max_text_w = W - 2 * margin_x

    ref_size = int(0.122 * W)
    body_size = int(0.0485 * W)
    leading = 1.36
    max_block = 0.62 * H

    def build(ref_sz: int, body_sz: int):
        """Lay out reference + body on a transparent canvas; return it and bbox."""
        ref_font = _font(REF_FONT, ref_sz, 700)
        while ref_font.getlength(reference) > 0.84 * W and ref_sz > int(0.05 * W):
            ref_sz = int(ref_sz * 0.97)
            ref_font = _font(REF_FONT, ref_sz, 700)
        body_font = _font(BODY_FONT, body_sz, 400)
        wrapped = wrap_text(verse_text, body_font, max_text_w)
        canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        draw = ImageDraw.Draw(canvas)
        draw.text((W / 2, 0), reference, font=ref_font, fill=REF_COLOR + (255,), anchor="ma")
        yy = draw.textbbox((W / 2, 0), reference, font=ref_font, anchor="ma")[3] + gap
        for line in wrapped:
            draw.text((W / 2, yy), line, font=body_font, fill=BODY_COLOR + (255,), anchor="ma")
            yy += body_sz * leading
        return canvas, ref_font, body_font, wrapped

    # Shrink until the measured ink fits the target block height.
    layer, ref_font, body_font, lines = build(ref_size, body_size)
    for _ in range(20):
        ink = layer.getbbox()
        block_h = ink[3] - ink[1]
        if block_h <= max_block or body_size <= int(0.024 * W):
            break
        factor = max(0.90, max_block / block_h)
        body_size = max(int(0.024 * W), int(body_size * factor))
        ref_size = max(int(0.05 * W), int(ref_size * (factor ** 0.5)))
        layer, ref_font, body_font, lines = build(ref_size, body_size)

    ink = layer.getbbox()
    dy = int(round((H - (ink[3] - ink[1])) / 2 - ink[1]))
    img = img.convert("RGBA")
    img.alpha_composite(layer, (0, dy))

    img = img.convert("RGB").resize((width, height), Image.LANCZOS)
    img = _texture(img, bg_rgb)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.suffix.lower() in (".jpg", ".jpeg"):
        _save_jpeg(img, out, quality)
    else:
        img.save(out)
    return out
