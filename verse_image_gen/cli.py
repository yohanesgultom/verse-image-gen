#!/usr/bin/env python3
"""Command-line entry points for the three bundled scripts."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

from .bible import fetch_verse
from .render import BG_COLORS, render_quote
from .telegram import bot_token, send_message, send_photo

DEFAULT_KEEP = 100


def _slug(reference: str) -> str:
    """Accept 'Yohanes 3:16' or 'yohanes+3:16' and return the URL slug."""
    return re.sub(r"\s+", "+", reference.strip()).lower()


def _chat_id(value: str | None) -> str:
    chat_id = value or os.environ.get("VERSE_IMAGE_CHAT_ID", "")
    if not chat_id:
        raise SystemExit(
            "No chat id: pass --chat-id or set VERSE_IMAGE_CHAT_ID."
        )
    return chat_id


def _prune(directory: Path, keep: int) -> None:
    """Keep only the newest ``keep`` verse-*.jpg files."""
    files = sorted(directory.glob("verse-*.jpg"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in files[keep:]:
        try:
            old.unlink()
        except OSError:
            pass


def main_random_bible_verse(argv: list[str] | None = None) -> int:
    """random-bible-verse: print a verse (and optionally deliver it)."""
    ap = argparse.ArgumentParser(
        prog="random_bible_verse.py",
        description="Print a random (or specific) Indonesian TB verse from alkitab.mobi.",
    )
    ap.add_argument("reference", nargs="?",
                    help="alkitab.mobi slug, e.g. 'yohanes+3:16' or 'Yohanes 3:16' "
                         "(default: a random favourite)")
    ap.add_argument("--json", action="store_true", help="Emit JSON instead of Markdown")
    ap.add_argument("--send", action="store_true", help="Deliver to Telegram as a text message")
    ap.add_argument("--chat-id", help="Telegram chat id (or VERSE_IMAGE_CHAT_ID)")
    ap.add_argument("--env-file", help="Read TELEGRAM_BOT_TOKEN from this file")
    ap.add_argument("--attempts", type=int, default=5, help="Fetch attempts (default: 5)")
    ap.add_argument("--timeout", type=int, default=30, help="Per-request timeout seconds")
    ap.add_argument("--verify-ssl", action="store_true",
                    help="Verify TLS against alkitab.mobi (default: off; their chain "
                         "fails on some OpenSSL builds)")
    args = ap.parse_args(argv)

    reference, text = fetch_verse(
        _slug(args.reference) if args.reference else None,
        attempts=args.attempts,
        timeout=args.timeout,
        verify_ssl=args.verify_ssl,
    )

    if args.json:
        print(json.dumps({"reference": reference, "text": text}, ensure_ascii=False))
    else:
        print(f"*{reference}*")
        print(f"> {text}")

    if args.send:
        token = bot_token(args.env_file)
        message_id = send_message(f"*{reference}*\n{text}", _chat_id(args.chat_id), token=token)
        print(f"sent message_id={message_id}", file=sys.stderr)
    return 0


def main_quote_image(argv: list[str] | None = None) -> int:
    """quote-image: render a reference + verse pair as a paper-texture card."""
    ap = argparse.ArgumentParser(
        prog="quote_image.py",
        description="Render a verse quote image.",
        epilog="Background palette: " + ", ".join(BG_COLORS),
    )
    ap.add_argument("reference", nargs="?", help="Verse reference, e.g. 'John 13:7'")
    ap.add_argument("verse", nargs="?", help="Verse text")
    ap.add_argument("-", "--stdin", action="store_true", dest="stdin",
                    help="Read reference + verse from stdin (two lines)")
    ap.add_argument("--file", help="Read reference + verse from a file (two lines)")
    ap.add_argument("-o", "--out", default="quote.jpg", help="Output path (default: quote.jpg)")
    ap.add_argument("--attribution", help="Optional sign-off appended inline, e.g. '- Jesus'")
    ap.add_argument("--width", type=int, default=736, help="Output width (default: 736)")
    ap.add_argument("--height", type=int, default=1104, help="Output height (default: 1104)")
    ap.add_argument("--scale", type=int, default=2, help="Supersampling factor 1-4 (default: 2)")
    ap.add_argument("--bg", help="Background hex colour, e.g. #E6CDCC (default: random)")
    ap.add_argument("--quality", type=int, default=78,
                    help="JPEG quality ceiling; auto-lowered to cap file size (default: 78)")
    args = ap.parse_args(argv)

    if args.stdin or args.reference == "-":
        ref, text = _first_two_lines(sys.stdin.read())
    elif args.file:
        ref, text = _first_two_lines(Path(args.file).read_text(encoding="utf-8"))
    elif args.reference and args.verse:
        ref, text = args.reference, args.verse
    else:
        ap.error("Provide 'REFERENCE VERSE', --file PATH, or '-' to read stdin.")

    path = render_quote(ref, text, args.out, args.width, args.height,
                        args.attribution, args.scale, args.bg, args.quality)
    print(path)
    return 0


def _first_two_lines(text: str) -> tuple[str, str]:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if len(lines) < 2:
        raise SystemExit("Need two non-empty lines: verse reference, then verse text.")
    return lines[0], " ".join(lines[1:])


def main_verse_image(argv: list[str] | None = None) -> int:
    """verse-image: fetch a verse and render it (optionally upload to Telegram)."""
    default_out = os.environ.get("VERSE_IMAGE_OUT_DIR") or (Path.home() / "verse-images")
    ap = argparse.ArgumentParser(
        prog="verse_image.py",
        description="Random TB verse -> quote image.",
    )
    ap.add_argument("reference", nargs="?",
                    help="alkitab.mobi slug, e.g. 'yohanes+3:16' (default: random favourite)")
    ap.add_argument("--out", help="Exact output path (overrides --out-dir)")
    ap.add_argument("--out-dir", default=str(default_out),
                    help="Directory for generated images (default: $VERSE_IMAGE_OUT_DIR "
                         "or ~/verse-images)")
    ap.add_argument("--send", action="store_true",
                    help="Upload to Telegram directly and print nothing on success")
    ap.add_argument("--chat-id", help="Telegram chat id (or VERSE_IMAGE_CHAT_ID)")
    ap.add_argument("--env-file", help="Read TELEGRAM_BOT_TOKEN from this file")
    ap.add_argument("--width", type=int, default=736)
    ap.add_argument("--height", type=int, default=1104)
    ap.add_argument("--scale", type=int, default=2, help="Supersampling factor (default: 2)")
    ap.add_argument("--bg", help="Background hex colour (default: random from palette)")
    ap.add_argument("--quality", type=int, default=78, help="JPEG quality ceiling (default: 78)")
    ap.add_argument("--keep", type=int, default=DEFAULT_KEEP,
                    help=f"Images to retain in --out-dir (default: {DEFAULT_KEEP})")
    ap.add_argument("--attempts", type=int, default=5, help="Fetch attempts (default: 5)")
    ap.add_argument("--timeout", type=int, default=30, help="Per-request timeout seconds")
    ap.add_argument("--verify-ssl", action="store_true",
                    help="Verify TLS against alkitab.mobi (default: off)")
    args = ap.parse_args(argv)

    reference, verse = fetch_verse(
        _slug(args.reference) if args.reference else None,
        attempts=args.attempts,
        timeout=args.timeout,
        verify_ssl=args.verify_ssl,
    )

    out_dir = Path(args.out_dir).expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)
    out = Path(args.out).expanduser() if args.out else out_dir / f"verse-{datetime.now():%Y%m%d-%H%M%S}.jpg"
    path = render_quote(reference, verse, out, args.width, args.height,
                        None, args.scale, args.bg, args.quality)

    if out.parent == out_dir:
        _prune(out_dir, args.keep)

    if args.send:
        message_id = send_photo(path, _chat_id(args.chat_id), token=bot_token(args.env_file))
        print(f"sent {path.name} message_id={message_id}", file=sys.stderr)
        return 0

    print(f"MEDIA:{path.resolve()}")
    return 0
