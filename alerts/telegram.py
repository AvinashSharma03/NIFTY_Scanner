"""Minimal Telegram Bot API client for the daily digest.

The bot token is read from the environment (or a local ``.env`` file) and is
never written to logs or included in error messages.
"""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path

import requests


API_URL = "https://api.telegram.org/bot{token}/sendMessage"
MAX_MESSAGE = 3900

# A dropped connection or a 5xx from Telegram used to lose the whole day's
# digest, and the next trigger is not guaranteed: GitHub's scheduler in this
# repo has run hours late. Retrying inside the send is the cheap insurance.
ATTEMPTS = 4
RETRY_STATUS = {408, 429, 500, 502, 503, 504}

logger = logging.getLogger(__name__)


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

        _post_with_retries(
            token,
            {
                "chat_id": chat_id,
                "text": chunk,
                "parse_mode": "HTML",
                "disable_web_page_preview": "true",
            },
        )

    return True


def _post_with_retries(token, payload):
    """POST one chunk, retrying transient failures with a backoff."""

    delay = 5

    for attempt in range(1, ATTEMPTS + 1):

        try:
            response = _post(token, payload)
        except TelegramError:

            if attempt == ATTEMPTS:
                raise

            logger.warning(
                "Telegram attempt %d/%d could not connect; retrying in %ds",
                attempt, ATTEMPTS, delay,
            )
            time.sleep(delay)
            delay *= 2
            continue

        if response.ok:
            return response

        description = ""

        try:
            description = response.json().get("description", "")
        except ValueError:
            pass

        if response.status_code not in RETRY_STATUS or attempt == ATTEMPTS:
            raise TelegramError(
                f"Telegram HTTP {response.status_code}: {description}"
            )

        wait = delay

        if response.status_code == 429:
            try:
                wait = int(
                    response.json()
                    .get("parameters", {})
                    .get("retry_after", delay)
                )
            except (ValueError, TypeError):
                pass
            wait = max(1, min(wait, 30))

        logger.warning(
            "Telegram HTTP %s on attempt %d/%d; retrying in %ds",
            response.status_code, attempt, ATTEMPTS, wait,
        )
        time.sleep(wait)
        delay *= 2

    raise TelegramError("Telegram send failed")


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
