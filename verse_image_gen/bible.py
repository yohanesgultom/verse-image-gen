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

BASE_URL = "https://alkitab.mobi/tb/passage/{slug}"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
}

# alkitab.mobi stores its reference anchors with an abbreviated book name, so
# callers should keep the slug they asked for and format it themselves.
FAVORITE_VERSES = """
1 Korintus 13:4-7
1 Raja-raja 18:21
1 Raja-raja 2:3
1 Samuel 16:7
1 Samuel 2:2
1 Tawarikh 16:11
1 Yohanes 4:4
1 Yohanes 4:10
1 Yohanes 4:19
2 Korintus 5:17
2 Raja-raja 17:38-39
2 Raja-raja 6:16
2 Samuel 22:31
2 Samuel 7:22
2 Tawarikh 7:14
2 Timotius 3:16-17
Amos 5:24
Amsal 3:5-6
Amsal 11:24
Amsal 11:25
Amsal 16:3
Amsal 18:10
Amsal 4:23
Ayub 1:21
Ayub 19:25
Ayub 23:10
Bilangan 23:19
Bilangan 6:24-26
Daniel 12:3
Daniel 3:17-18
Ester 4:14
Ester 9:22
Ezra 7:10
Filipi 4:6-7
Galatia 2:20
Galatia 5:16
Habakuk 2:4
Habakuk 3:17-18
Hagai 2:9
Hakim-hakim 5:31
Hakim-hakim 6:12
Hosea 14:4
Hosea 6:6
Ibrani 1:3
Ibrani 4:12
Ibrani 4:15-16
Ibrani 9:12
Ibrani 9:13-14
Ibrani 9:28
Ibrani 10:14
Imamat 19:18
Imamat 20:26
Kejadian 1:1
Kejadian 12:2-3
Kejadian 22:14
Kejadian 50:20
Keluaran 14:14
Keluaran 15:2
Keluaran 20:12
Kidung Agung 2:4
Kisah Para Rasul 1:8
Lukas 6:38
Lukas 10:42
Lukas 11:11-13
Lukas 12:6-7
Lukas 12:15
Maleakhi 3:10-12
Markus 12:30-31
Markus 11:23-24
Matius 11:28-30
Matius 22:37-39
Matius 28:19-20
Matius 5:14-16
Matius 6:33
Matius 7:7
Mazmur 1:1-3
Mazmur 103:1-2
Mazmur 119:105
Mazmur 121:1-2
Mazmur 23:1-2
Mazmur 25:12-13
Mazmur 27:1
Mazmur 34:8
Mazmur 37:4
Mazmur 46:1
Mazmur 51:10
Mazmur 91:1-2
Mazmur 91:4
Mazmur 91:5-6
Mazmur 91:7-9
Mazmur 91:14-16
Mikha 6:8
Mikha 7:18-19
Nahum 1:7
Nehemia 1:11
Nehemia 8:10
Obaja 1:17
Pengkhotbah 3:1
Pengkhotbah 9:10
Pengkhotbah 9:11
Ratapan 3:22-23
Roma 12:1-2
Roma 5:17
Roma 6:11
Roma 6:14
Roma 8:13
Roma 8:29-30
Rut 1:16-17
Rut 2:12
Rut 4:14-15
Titus 2:11-12
Ulangan 31:6
Ulangan 6:5
Ulangan 8:17-18
Wahyu 1:8
Wahyu 3:19
Wahyu 5:5
Wahyu 5:10
Wahyu 5:12
Wahyu 22:12
Yehezkiel 34:11
Yehezkiel 36:26
Yeremia 17:7-8
Yeremia 29:11
Yeremia 32:27
Yeremia 33:3
Yesaya 26:3
Yesaya 40:31
Yesaya 41:10
Yesaya 53:5
Yesaya 55:8-9
Yesaya 9:6
Yoel 2:28
Yohanes 10:10
Yohanes 10:27-28
Yohanes 14:6
Yohanes 3:16
Yosua 1:8
Yosua 24:15
Yudas 1:20-21
Yudas 1:24
Yunus 2:2
Zakharia 4:6
Zakharia 9:9
Zefanya 3:17
"""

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
    line = random.choice([ln for ln in FAVORITE_VERSES.strip().splitlines() if ln.strip()])
    return line.replace(" ", "+").lower()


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
