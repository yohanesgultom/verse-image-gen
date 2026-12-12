#!/usr/bin/env python3
"""Fetch Indonesian Bible (Terjemahan Baru) passages from alkitab.mobi.

The site has no public API, so this module scrapes the passage page. It keeps
the call surface small: :func:`fetch_verse` returns ``(reference, text)`` and
:func:`random_slug` picks a favourite reference in alkitab.mobi URL form.
"""

from __future__ import annotations

import os
import random
import re
import ssl
import time
import urllib.request
from pathlib import Path

BASE_URL = "https://alkitab.mobi/tb/passage/{slug}"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
}

# Favourite references live in the bundled plain-text file below (one
# per line) so they can be edited without touching code. Blank lines and
# `#` comments in that file are ignored by the loader.
FAVORITE_VERSES_PATH = Path(__file__).resolve().parent / "favorite_verses.txt"


def _load_favorite_verses(path: Path = FAVORITE_VERSES_PATH) -> tuple[str, ...]:
    """Load favourite references from ``path``, in file order, de-duplicated."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        raise RuntimeError(f"favorite verses file not found: {path}") from None
    verses: list[str] = []
    seen: set[str] = set()
    for raw in lines:
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        line = " ".join(stripped.split())  # collapse internal whitespace
        if line not in seen:
            seen.add(line)
            verses.append(line)
    if not verses:
        raise RuntimeError(f"no favorite verses found in {path}")
    return tuple(verses)


_FAVORITE_VERSES = _load_favorite_verses()
# Kept as a newline-joined string for backwards compatibility with callers
# that expect the old triple-quoted constant.
FAVORITE_VERSES = "\n".join(_FAVORITE_VERSES)


_LEADING_CROSSREF = re.compile(r"^\(\d+\s*[-\u2013]\s*\d+\)\s*")


def build_url(slug: str) -> str:
    """Build the passage URL from an alkitab.mobi slug ('yohanes+3:16')."""
    return BASE_URL.format(slug=slug)


def format_reference(slug: str) -> str:
    """Turn '1+raja-raja+2:3' into '1 Raja-raja 2:3'.

    The page title abbreviates book names (e.g. '1 Raj 2:3'), so the caller's
    own slug is the better source for a display reference.
    """
    ref = re.sub(r"\s+", " ", slug.replace("+", " ")).strip()
    match = re.match(r"^(\d+\s+)?(.*)$", ref)
    prefix, rest = (match.group(1) or ""), match.group(2)
    if rest:
        rest = rest[0].upper() + rest[1:]
    return f"{prefix}{rest}"


def _ssl_context(verify_ssl: bool | None) -> ssl.SSLContext | None:
    """alkitab.mobi's chain fails on some OpenSSL builds; documented opt-in."""
    if verify_ssl is None:
        verify_ssl = os.environ.get("VERSE_SSL_VERIFY", "0") == "1"
    return None if verify_ssl else ssl._create_unverified_context()


def fetch_html(
    url: str,
    attempts: int = 3,
    timeout: int = 30,
    verify_ssl: bool | None = None,
) -> str:
    """GET ``url`` and return the body, retrying transient failures."""
    last_err: Exception | None = None
    context = _ssl_context(verify_ssl)
    for attempt in range(attempts):
        try:
            request = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(request, context=context, timeout=timeout) as resp:
                return resp.read().decode("utf-8")
        except Exception as exc:  # noqa: BLE001 - retried below
            last_err = exc
            if attempt < attempts - 1:
                time.sleep(3)
    assert last_err is not None
    raise last_err


def parse(html: str) -> tuple[str, str]:
    """Extract ``(reference, verse_text)`` from a passage page."""
    reference = ""
    for span in re.findall(r'<span class="style3">(.*?)</span>', html, re.DOTALL):
        if "Daftar Ayat" in span or "Alkitab Mobile SABDA" in span:
            continue
        if re.search(r'href="[^"]*/tb/[A-Za-z]+/">[^<]+</a>', span) and re.search(
            r'href="[^"]*/tb/[A-Za-z]+/\d+/">[^<]+</a>', span
        ):
            text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", span)).strip()
            if text and ":" in text:
                reference = text
                break

    if not reference:
        title = re.search(r"<title>([^<]+)</title>", html)
        if title:
            in_title = re.search(r"([A-Za-z]+\s+\d+:\d+(?:-\d+)?)", title.group(1))
            if in_title:
                reference = in_title.group(1)

    verse_pattern = re.compile(
        r'<p><span class="style1"><span class="reftext"><a[^>]*>[^<]+</a></span>(.*?)</span></p>',
        re.DOTALL,
    )
    verses = []
    for fragment in verse_pattern.findall(html):
        text = re.sub(r"<[^>]+>", "", fragment).strip()
        text = _LEADING_CROSSREF.sub("", text)
        if text:
            verses.append(text)
    return reference, " ".join(verses).strip()


def random_slug() -> str:
    """A random favourite reference in URL-slug form."""
    return random.choice(_FAVORITE_VERSES).replace(" ", "+").lower()


def fetch_verse(
    slug: str | None = None,
    attempts: int = 5,
    timeout: int = 30,
    verify_ssl: bool | None = None,
) -> tuple[str, str]:
    """Fetch one passage, retrying network blips with exponential backoff.

    ``fetch_html``'s own retries are disabled (``attempts=1``) so the two
    loops do not multiply; backoff widens 2, 4, 8, 16s.
    """
    if slug is None:
        slug = random_slug()
    last_err: Exception | None = None
    for attempt in range(attempts):
        try:
            html = fetch_html(build_url(slug), attempts=1, timeout=timeout, verify_ssl=verify_ssl)
            _, text = parse(html)
            text = _LEADING_CROSSREF.sub("", " ".join(text.split())).strip()
            if not text:
                raise RuntimeError("empty verse text from alkitab.mobi")
            return format_reference(slug), text
        except Exception as exc:  # noqa: BLE001 - retried below
            last_err = exc
            if attempt < attempts - 1:
                time.sleep(min(2 ** attempt * 2, 20))
    raise RuntimeError(f"verse fetch failed after {attempts} attempts: {last_err}")
