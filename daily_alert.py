#!/usr/bin/env python
"""Post-close NIFTY analysis delivered to Telegram.

Typical use (from the project folder):

    venv\\Scripts\\python.exe daily_alert.py --dry-run
    venv\\Scripts\\python.exe daily_alert.py

The first command prints the message without sending it. The second refreshes
Yahoo data, builds the digest and sends it, then remembers which session was
sent so a retry of the scheduled task does not duplicate the alert.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

import pandas as pd

from alerts.daily_report import build_message, prepare_frame
from alerts.telegram import (
    TelegramError,
    load_env,
    send_message,
    telegram_config,
)
from backtest.event_study import fetch_history
from backtest.pattern_stats import load_pattern_stats


IST = timezone(timedelta(hours=5, minutes=30))
STATE_PATH = ROOT / "alert_state.json"
LOG_DIR = ROOT / "logs"
MARKET_CLOSE = time(15, 30)

# How old a never-sent session may be and still be delivered. GitHub drops
# scheduled slots silently (whole days have gone missing), so a session is kept
# recoverable for a few days instead of being lost the moment midnight passes.
# Three days covers a weekend: Friday's digest still goes out on Monday.
CATCH_UP_DAYS = 3

# A market holiday produces no bar, and so does a broken Yahoo feed. Nothing
# else in the pipeline can tell them apart, so the watchdog only complains once
# the chat has gone this many days without any digest: a normal week always
# delivers one, and a holiday cluster stays under it.
STALE_FEED_DAYS = 6

logger = logging.getLogger("daily_alert")


def parse_args():
    parser = argparse.ArgumentParser(
        description="Send the daily NIFTY digest to Telegram."
    )
    parser.add_argument(
        "--date",
        help="Report a specific session (YYYY-MM-DD); skips the freshness check.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the message instead of sending it.",
    )
    parser.add_argument(
        "--no-refresh",
        action="store_true",
        help=(
            "Use the cached nifty_history.csv and macro_context.csv "
            "without downloading."
        ),
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Send even if this session was already sent.",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Only write to logs/daily_alert.log.",
    )
    parser.add_argument(
        "--watchdog",
        action="store_true",
        help=(
            "Run late in the day: warn when today's session closed but no "
            "digest was sent. Exits 1 when the digest is missing."
        ),
    )
    return parser.parse_args()


def setup_logging(quiet):
    LOG_DIR.mkdir(exist_ok=True)

    handlers = [
        logging.FileHandler(LOG_DIR / "daily_alert.log", encoding="utf-8")
    ]

    if not quiet:
        handlers.append(logging.StreamHandler())

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=handlers,
    )


def read_state():
    if not STATE_PATH.exists():
        return {}

    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        logger.warning("Could not read %s", STATE_PATH.name)
        return {}


def write_state(session):
    payload = {
        "last_sent_session": session.strftime("%Y-%m-%d"),
        "last_sent_at": datetime.now(IST).isoformat(timespec="seconds"),
    }
    STATE_PATH.write_text(
        json.dumps(payload, indent=2), encoding="utf-8"
    )


def load_data(no_refresh):
    """Return (frame, used_cache_after_failure)."""

    if no_refresh:
        return fetch_history(), False

    try:
        return fetch_history(refresh=True), False
    except Exception:
        logger.exception("Yahoo refresh failed; falling back to cached data")
        return fetch_history(), True


def pick_session(df, requested):
    if requested:
        target = pd.Timestamp(requested)
        eligible = df.index[df.index <= target]

        if len(eligible) == 0:
            raise ValueError(f"No sessions on or before {requested}")

        return eligible[-1]

    return df.index[-1]


def catch_up_allowed(session, now):
    """Whether an unsent session is still young enough to deliver."""

    age = (now.date() - session.date()).days

    return 0 <= age <= CATCH_UP_DAYS


def drop_partial_session(df):
    """Ignore today's bar when the script is run before the close."""

    now = datetime.now(IST)

    if (
        len(df)
        and df.index[-1].date() == now.date()
        and now.time() < MARKET_CLOSE
    ):
        logger.info("Dropping today's unfinished candle")
        return df.iloc[:-1]

    return df


def already_sent_today():
    """Whether today's session is already in the state file.

    The scheduled slots run every 15 minutes; after the digest goes out the
    remaining ones should cost a state-file read, not a Yahoo download.
    """

    return (
        read_state().get("last_sent_session")
        == datetime.now(IST).date().isoformat()
    )


def watchdog(token, chat_id, dry_run=False):
    """Warn when a closed session never got a digest.

    GitHub drops scheduled triggers silently, so a day can pass with no run
    and no failure. This runs on the last slot: if the session closed, the
    state file has nothing for it, and no warning was sent yet, it messages
    the chat and exits non-zero so the workflow files an issue.
    """

    try:
        df = fetch_history()
    except Exception:
        logger.exception("Watchdog: could not read the NIFTY history")
        return 1

    if df.empty:
        logger.error("Watchdog: NIFTY history is empty")
        return 1

    df = drop_partial_session(df)

    if df.empty:
        logger.error("Watchdog: no completed sessions")
        return 1

    session = df.index[-1]
    today = datetime.now(IST).date()

    if session.date() != today:
        # Holiday, or Yahoo never published today's bar: nothing is missing
        # today. But a whole week of it means the feed or the triggers are
        # broken, and every other check would stay green and silent.
        last = read_state().get("last_sent_session")

        try:
            quiet_days = (today - date.fromisoformat(last)).days
        except (TypeError, ValueError):
            quiet_days = None

        if quiet_days is None or quiet_days >= STALE_FEED_DAYS:
            return stale_feed_alarm(
                session, today, quiet_days, token, chat_id, dry_run
            )

        logger.info(
            "Watchdog: no session for %s (latest is %s); nothing to send",
            today,
            session.date(),
        )
        return 0

    session_text = session.strftime("%Y-%m-%d")
    state = read_state()

    if state.get("last_sent_session") == session_text:
        logger.info("Watchdog: digest for %s confirmed sent", session_text)
        return 0

    warning = (
        "⚠️ <b>No NIFTY digest today</b>\n"
        f"The {session_text} session closed but no alert went out — every "
        "scheduled slot failed or was dropped.\n"
        "It will be sent automatically on the next morning slot; to get it "
        "now, open Actions → Daily NIFTY alert → Run workflow."
    )

    if dry_run:
        print(warning)
        logger.info("Watchdog dry run (%s not sent)", session_text)
        return 0

    logger.error("Watchdog: no digest was sent for %s", session_text)

    already_warned = state.get("last_missed_session") == session_text

    if not already_warned and token and chat_id:
        try:
            send_message(warning, token, chat_id)
        except TelegramError:
            logger.exception("Watchdog: could not send the warning")

    state["last_missed_session"] = session_text
    STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")

    return 1


def stale_feed_alarm(session, today, quiet_days, token, chat_id, dry_run):
    """Complain once a day when no digest has gone out for a long time."""

    span = f"{quiet_days} days" if quiet_days is not None else "many days"
    warning = (
        "⚠️ <b>NIFTY digest has gone quiet</b>\n"
        f"Newest bar is {session:%d %b %Y} and nothing has been sent for "
        f"{span}. Either the market has been closed all week, or the Yahoo "
        "feed or the scheduled triggers are broken.\n"
        "Open Actions → Daily NIFTY alert → Run workflow to check."
    )

    if dry_run:
        print(warning)
        logger.info("Stale-feed watchdog dry run")
        return 0

    key = today.isoformat()
    state = read_state()

    if state.get("last_stale_alarm") != key:
        if token and chat_id:
            try:
                send_message(warning, token, chat_id)
            except TelegramError:
                logger.exception("Watchdog: could not send the stale-feed alarm")

    state["last_stale_alarm"] = key
    STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")
    logger.error(
        "Watchdog: newest bar is %s and no digest for %s", session.date(), span
    )

    return 0


def notify_failure(detail, token, chat_id):
    if not token or not chat_id:
        return

    try:
        send_message(
            "⚠️ <b>NIFTY daily alert failed</b>\n" + detail[:500],
            token,
            chat_id,
        )
    except TelegramError:
        logger.exception("Could not send the failure notice")


def main():
    args = parse_args()
    setup_logging(args.quiet)

    token = ""
    chat_id = ""

    if not args.dry_run:
        load_env(ROOT / ".env")
        token, chat_id = telegram_config()

        if not token or not chat_id:
            message = (
                "Telegram is not configured. Copy .env.example to .env and "
                "set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID."
            )
            logger.error(message)
            print(message, file=sys.stderr)
            return 2

    if args.watchdog:
        return watchdog(token, chat_id, dry_run=args.dry_run)

    if not args.date and not args.force and already_sent_today():
        logger.info("Today's digest was already sent; skipping this slot")
        return 0

    try:
        df, stale = load_data(args.no_refresh)

        if df.empty:
            raise RuntimeError("NIFTY history is empty")

        if not args.date:
            df = drop_partial_session(df)

            if df.empty:
                raise RuntimeError("No completed sessions in the history")

        session = pick_session(df, args.date)
        now = datetime.now(IST)
        late = False

        if not args.date:
            if not catch_up_allowed(session, now):
                logger.info(
                    "Latest completed session is %s, outside the %d-day "
                    "catch-up window; nothing to send (Yahoo may not have "
                    "published a newer bar).",
                    session.date(),
                    CATCH_UP_DAYS,
                )
                return 0

            late = session.date() != now.date()

            if late:
                logger.warning(
                    "Catch-up: %s was never sent (%d day(s) old); "
                    "delivering it now",
                    session.date(),
                    (now.date() - session.date()).days,
                )

        state = read_state()
        already_sent = (
            state.get("last_sent_session") == session.strftime("%Y-%m-%d")
        )

        if already_sent and not args.force and not args.dry_run:
            logger.info("%s was already sent; skipping", session.date())
            return 0

        stats = load_pattern_stats()

        frame = prepare_frame(df, refresh_macro=not args.no_refresh)
        message = build_message(
            frame, stats, session, stale=stale, late=late,
            sector_refresh=not args.no_refresh,
        )

        if args.dry_run:
            print(message)
            logger.info("Dry run for %s (%d characters)", session.date(), len(message))
            return 0

        send_message(message, token, chat_id)
        write_state(session)

        logger.info(
            "Sent %s (%d characters)", session.date(), len(message)
        )
        return 0

    except Exception as exc:
        logger.exception("Daily alert failed")
        notify_failure(escape_detail(str(exc)), token, chat_id)
        return 1


def escape_detail(text):
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


if __name__ == "__main__":
    raise SystemExit(main())
