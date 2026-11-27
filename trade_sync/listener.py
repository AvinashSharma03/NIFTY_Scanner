"""Read the private group and hand each message to the executor.

Two transports:

* user mode (default) - a Telethon user session, i.e. your own Telegram
  account. This is the reliable way to read a private group you are a member
  of, with no bot admin rights needed. The first run asks for your phone
  number and the login code; the session file then lets it start unattended.
* bot mode - long-polling getUpdates for a bot added to the group. A bot only
  receives ordinary group messages when its privacy mode is off in BotFather
  or it is a group admin, so check that first.

Both run the (blocking) executor in a worker thread so Telegram keeps
receiving while an order is being placed.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path

import requests

from .config import Settings
from .executor import Result, TradeExecutor

logger = logging.getLogger("trade_sync.listener")

MAX_TEXT = 4000


# --------------------------------------------------------------------------
# User mode (Telethon)
# --------------------------------------------------------------------------


def run_user_listener(settings: Settings, executor: TradeExecutor) -> None:
    try:
        from telethon import TelegramClient, events
        from telethon.tl.functions.channels import JoinChannelRequest
        from telethon.tl.functions.messages import (
            CheckChatInviteRequest,
            ImportChatInviteRequest,
        )
    except ImportError:
        raise SystemExit(
            "Telethon is not installed. Run: "
            "venv\\Scripts\\pip.exe install -r requirements.txt"
        )

    async def main() -> None:
        client = TelegramClient(
            str(settings.session_path), settings.api_id, settings.api_hash
        )
        await client.start()
        entity = await _resolve_entity(
            client, settings.group, JoinChannelRequest, CheckChatInviteRequest,
            ImportChatInviteRequest,
        )
        me = await client.get_me()
        print(
            f"Listening to {getattr(entity, 'title', settings.group)} "
            f"as {me.first_name or me.username} "
            f"({'LIVE' if settings.live else 'DRY RUN'}). Ctrl+C to stop."
        )

        @client.on(events.NewMessage(chats=entity))
        async def on_message(event):  # noqa: ANN001
            try:
                sender = await event.get_sender()
                sender_id = str(getattr(sender, "id", "") or "")
                sender_name = (
                    getattr(sender, "username", None)
                    or " ".join(
                        filter(
                            None,
                            [
                                getattr(sender, "first_name", "") or "",
                                getattr(sender, "last_name", "") or "",
                            ],
                        )
                    ).strip()
                )
                is_bot = bool(getattr(sender, "bot", False))

                loop = asyncio.get_running_loop()
                result: Result | None = await loop.run_in_executor(
                    None,
                    executor.handle_message,
                    event.chat_id,
                    event.message.id,
                    event.raw_text or "",
                    sender_id,
                    sender_name,
                    is_bot,
                )
                if result is not None:
                    print(result.describe(), flush=True)
            except Exception:
                logger.exception("Message handling failed")

        await client.run_until_disconnected()

    asyncio.run(main())


async def _resolve_entity(
    client, group: str, JoinChannelRequest, CheckChatInviteRequest,
    ImportChatInviteRequest,
):
    """Accept an @username, a numeric id, or a t.me/+ invite link."""

    target = group.strip()

    if "t.me/" in target or "telegram.me/" in target:
        tail = target.split("t.me/")[-1].split("telegram.me/")[-1]
        tail = tail.split("?")[0].rstrip("/")

        if tail.startswith("+") or tail.startswith("joinchat/"):
            invite_hash = tail.replace("joinchat/", "").lstrip("+")
            try:
                result = await client(CheckChatInviteRequest(invite_hash))
                already = getattr(result, "chat", None)
                if already is not None:
                    print("Already a member of the group.")
                    return already
            except Exception:
                pass

            updates = await client(ImportChatInviteRequest(invite_hash))
            for chat in getattr(updates, "chats", []) or []:
                return chat
            raise SystemExit("Joined the invite but Telegram returned no chat")

        return await client.get_entity(tail)

    if target.startswith("@"):
        return await client.get_entity(target)

    try:
        return await client.get_entity(int(target))
    except ValueError:
        return await client.get_entity(target)


# --------------------------------------------------------------------------
# Bot mode (long polling)
# --------------------------------------------------------------------------


def run_bot_listener(settings: Settings, executor: TradeExecutor) -> None:
    token = settings.bot_token
    if not token:
        raise SystemExit("TELEGRAM_BOT_TOKEN is empty")

    base = f"https://api.telegram.org/bot{token}"
    offset = _read_offset(settings.bot_offset_path)

    print(
        f"Polling for updates for chat {settings.group} "
        f"({'LIVE' if settings.live else 'DRY RUN'}). Ctrl+C to stop."
    )

    while True:
        try:
            response = requests.get(
                f"{base}/getUpdates",
                params={
                    "timeout": 25,
                    "offset": offset,
                    "allowed_updates": json.dumps(["message"]),
                },
                timeout=40,
            )
            payload = response.json()
        except requests.RequestException:
            logger.warning("Telegram poll failed; retrying in 5s")
            time.sleep(5)
            continue
        except ValueError:
            logger.warning("Telegram returned a non-JSON response; retrying")
            time.sleep(5)
            continue

        if not payload.get("ok"):
            logger.error("Telegram error: %s", payload.get("description"))
            if response.status_code == 401:
                raise SystemExit("Telegram rejected the bot token")
            time.sleep(5)
            continue

        for update in payload.get("result", []):
            offset = int(update["update_id"]) + 1
            _write_offset(settings.bot_offset_path, offset)

            message = update.get("message") or {}
            chat = message.get("chat") or {}
            chat_id = chat.get("id")
            chat_name = chat.get("username") or chat.get("title") or ""

            if not _is_target_chat(settings.group, chat_id, chat_name):
                continue

            sender = message.get("from") or {}
            text = message.get("text") or message.get("caption") or ""

            try:
                result = executor.handle_message(
                    chat_id=chat_id,
                    message_id=message.get("message_id"),
                    text=text,
                    sender=str(sender.get("id", "")),
                    sender_name=sender.get("username") or sender.get("first_name") or "",
                    is_bot=bool(sender.get("is_bot")),
                )
            except Exception:
                logger.exception("Message handling failed")
                continue

            if result is not None:
                print(result.describe(), flush=True)


def _is_target_chat(group: str, chat_id, chat_name: str) -> bool:
    target = group.strip()

    if target.startswith("@"):
        return chat_name.lower() == target[1:].lower()

    try:
        return int(target) == int(chat_id)
    except (TypeError, ValueError):
        # A t.me link or title: match the title as a last resort.
        return bool(chat_name) and target.rstrip("/").endswith(chat_name)


def _read_offset(path: Path) -> int:
    try:
        return int(path.read_text(encoding="utf-8").strip() or 0)
    except (OSError, ValueError):
        return 0


def _write_offset(path: Path, offset: int) -> None:
    try:
        path.write_text(str(offset), encoding="utf-8")
    except OSError:
        pass
