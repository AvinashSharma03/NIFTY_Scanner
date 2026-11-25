"""Minimal Telegram Bot API client for the daily digest.

The bot token is read from the environment (or a local ``.env`` file) and is
never written to logs or included in error messages.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import requests


API_URL = "https://api.telegram.org/bot{token}/sendMessage"
MAX_MESSAGE = 3900


class TelegramError(RuntimeError):
    """A Telegram send failed, with the token kept out of the message."""


def load_env(path):
    """Load KEY=VALUE lines from ``path`` without overriding real env vars."""

    env_path = Path(path)

    if not env_path.exists():
        return

    for raw in env_path.read_text(encoding="utf-8").splitlines():

        line = raw.strip()

        if not line or line.startswith("#"):
            continue

        if line.startswith("export "):
            line = line[len("export "):].lstrip()

        key, separator, value = line.partition("=")

        if not separator:
            continue

        key = key.strip()
        value = value.strip().strip('"').strip("'")

        if key:
            os.environ.setdefault(key, value)


def telegram_config():
    """Return (token, chat_id) from the environment, either may be empty."""

    return (
        os.environ.get("TELEGRAM_BOT_TOKEN", "").strip(),
        os.environ.get("TELEGRAM_CHAT_ID", "").strip(),
    )


def split_message(text, limit=MAX_MESSAGE):
    """Split a long message on line boundaries to fit Telegram's limit."""

    if len(text) <= limit:
        return [text]

    chunks = []
    current = ""

    for line in text.splitlines(keepends=True):

        while len(line) > limit:
            if current:
                chunks.append(current.rstrip())
                current = ""
            chunks.append(line[:limit])
            line = line[limit:]

        if len(current) + len(line) > limit:
            chunks.append(current.rstrip())
            current = ""

        current += line

    if current.strip():
        chunks.append(current.rstrip())

    return chunks or [text[:limit]]


def send_message(text, token, chat_id):
    """Send an HTML message, splitting it when necessary."""

    if not token or not chat_id:
        raise TelegramError("Telegram token or chat id is missing")

    for chunk in split_message(text):

        payload = {
            "chat_id": chat_id,
            "text": chunk,
            "parse_mode": "HTML",
            "disable_web_page_preview": "true",
        }

        response = _post(token, payload)

        if response.status_code == 429:

            retry_after = 3

            try:
                retry_after = int(
                    response.json()
                    .get("parameters", {})
                    .get("retry_after", retry_after)
                )
            except (ValueError, TypeError):
                pass

            time.sleep(min(retry_after, 30))
            response = _post(token, payload)

        if not response.ok:

            description = ""

            try:
                description = response.json().get("description", "")
            except ValueError:
                pass

            raise TelegramError(
                f"Telegram HTTP {response.status_code}: {description}"
            )

    return True


def _post(token, payload):
    """POST without letting requests put the token-bearing URL in an error."""

    try:
        return requests.post(
            API_URL.format(token=token),
            data=payload,
            timeout=25,
        )
    except requests.RequestException as exc:
        raise TelegramError(
            f"Telegram request failed ({type(exc).__name__})"
        ) from None
