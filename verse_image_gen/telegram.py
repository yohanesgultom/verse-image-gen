#!/usr/bin/env python3
"""Minimal Telegram delivery: text messages and photo uploads.

Only the Bot API is used — no third-party client. Photo uploads shell out to
``curl`` on purpose: it keeps delivery independent of any Python HTTP stack
quirks and gives a hard per-request timeout plus retries.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

TOKEN_RE = re.compile(r"^\d{5,}:[A-Za-z0-9_-]{30,}$")
API = "https://api.telegram.org/bot{token}/{method}"


def bot_token(env_file: str | os.PathLike | None = None) -> str:
    """Token from ``TELEGRAM_BOT_TOKEN``, else from a nearby ``.env`` file.

    Lookup order: ``env_file`` argument, ``$VERSE_IMAGE_ENV_FILE``,
    ``./.env``, ``~/.env``, ``$HERMES_HOME/.env``. Values are validated so a
    masked placeholder (``***``) is never mistaken for a token.
    """
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip().strip("'\"")
    if TOKEN_RE.match(token):
        return token

    candidates = [
        env_file,
        os.environ.get("VERSE_IMAGE_ENV_FILE"),
        Path.cwd() / ".env",
        Path.home() / ".env",
        Path(os.environ.get("HERMES_HOME", "")) / ".env" if os.environ.get("HERMES_HOME") else None,
    ]
    for candidate in candidates:
        if not candidate:
            continue
        path = Path(candidate)
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.startswith("TELEGRAM_BOT_TOKEN="):
                continue
            value = line.split("=", 1)[1].strip().strip("'\"")
            if TOKEN_RE.match(value):
                return value
    raise RuntimeError(
        "TELEGRAM_BOT_TOKEN is not set (checked the environment and .env files); "
        "export it or pass --env-file"
    )


def send_message(
    text: str,
    chat_id: str | int,
    token: str | None = None,
    parse_mode: str | None = "Markdown",
    attempts: int = 3,
    timeout: int = 20,
) -> str:
    """Send a text message; returns the Telegram message_id.

    If Telegram rejects the Markdown entities, the message is resent as plain
    text rather than failing the whole delivery.
    """
    token = token or bot_token()
    payload: dict[str, object] = {"chat_id": str(chat_id), "text": text}
    if parse_mode:
        payload["parse_mode"] = parse_mode

    last = ""
    for attempt in range(attempts):
        try:
            request = urllib.request.Request(
                API.format(token=token, method="sendMessage"),
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=timeout) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            return str(body.get("result", {}).get("message_id", "?"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:200]
            last = f"http={exc.code} {detail}"
            if exc.code == 400 and payload.pop("parse_mode", None):
                continue  # malformed entities: retry once as plain text
        except Exception as exc:  # noqa: BLE001 - retried below
            last = f"{type(exc).__name__}: {exc}"
        if attempt < attempts - 1:
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"telegram sendMessage failed after {attempts} attempts: {last}")


def send_photo(
    path: str | os.PathLike,
    chat_id: str | int,
    token: str | None = None,
    attempts: int = 3,
    timeout: int = 90,
) -> str:
    """Upload ``path`` as a photo via curl; returns the Telegram message_id."""
    token = token or bot_token()
    photo = Path(path)
    if not photo.is_file():
        raise FileNotFoundError(photo)

    last = ""
    for attempt in range(attempts):
        proc = subprocess.run(
            [
                "curl", "-sS", "--http1.1", "--max-time", str(timeout),
                "-w", "\n%{http_code}",
                "-F", f"chat_id={chat_id}",
                "-F", f"photo=@{photo}",
                API.format(token=token, method="sendPhoto"),
            ],
            capture_output=True,
            text=True,
            timeout=timeout + 10,
        )
        body, _, code = proc.stdout.rpartition("\n")
        if code.strip() == "200" and '"ok":true' in body.replace(" ", ""):
            try:
                return str(json.loads(body)["result"]["message_id"])
            except Exception:  # noqa: BLE001 - message_id is informational
                return "?"
        last = f"http={code.strip()} {proc.stderr.strip()[:150]} {body.strip()[:150]}"
        if attempt < attempts - 1:
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"telegram sendPhoto failed after {attempts} attempts: {last}")
