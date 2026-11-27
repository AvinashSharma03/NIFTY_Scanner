#!/usr/bin/env python
"""Telegram trade calls -> Delta Exchange orders.

    venv\\Scripts\\python.exe -m trade_sync.main --check
    venv\\Scripts\\python.exe -m trade_sync.main --message "BTCUSD long entry 68000 sl 67500 tp 69000"
    venv\\Scripts\\python.exe -m trade_sync.main --file calls.txt
    venv\\Scripts\\python.exe -m trade_sync.main            # listen, dry run
    venv\\Scripts\\python.exe -m trade_sync.main --live     # listen and trade

Every command is a dry run unless --live is passed (or TRADE_EXECUTE=true).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from alerts.telegram import send_message  # noqa: E402
from trade_sync.config import Settings, load_settings  # noqa: E402
from trade_sync.delta import DeltaError  # noqa: E402
from trade_sync import sizing  # noqa: E402
from trade_sync.executor import TradeExecutor  # noqa: E402
from trade_sync.signals import parse  # noqa: E402


def parse_args():
    parser = argparse.ArgumentParser(
        description="Read a Telegram trading group and mirror the calls on Delta Exchange."
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Place real orders. Without this the agent only reports what it would do.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify API keys, product lookup, balance and Telegram config, then exit.",
    )
    parser.add_argument(
        "--message",
        action="append",
        default=[],
        help="Parse (and in --live mode, execute) one message. Repeatable.",
    )
    parser.add_argument(
        "--file",
        help="Read messages from a text file, one per line, and process them.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print parsed signals and results as JSON.",
    )
    parser.add_argument("--env", default=str(ROOT / ".env"), help="Path to the .env file.")
    parser.add_argument("--quiet", action="store_true", help="Only log to logs/trade_sync.log.")
    return parser.parse_args()


def setup_logging(settings: Settings, quiet: bool) -> None:
    settings.log_file.parent.mkdir(parents=True, exist_ok=True)
    handlers = [logging.FileHandler(settings.log_file, encoding="utf-8")]
    if not quiet:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        handlers=handlers,
    )


def make_notifier(settings: Settings):
    if not settings.alert_bot_token or not settings.alert_chat_id:
        return None

    def notify(text: str) -> None:
        send_message(text, settings.alert_bot_token, settings.alert_chat_id)

    return notify


def banner(settings: Settings) -> None:
    mode = "LIVE - real orders" if settings.live else "DRY RUN - no orders"
    print(f"Delta {settings.environment} | {mode}")
    if settings.live:
        print(
            f"risk {settings.risk_pct:g}% per trade, leverage {settings.leverage:g}, "
            f"max {settings.max_open_positions} open, "
            f"max {settings.max_signals_per_hour}/hour"
        )


def cmd_check(settings: Settings, executor: TradeExecutor) -> int:
    print(f"environment      {settings.environment}")
    print(f"base url         {executor.client.base_url}")
    print(f"live             {settings.live}")
    print(f"telegram mode    {settings.telegram_mode}")
    print(f"group            {settings.group or '(unset)'}")
    print(f"session file     {settings.session_path}")

    problems = settings.problems()
    if problems:
        print("\nconfiguration problems:")
        for problem in problems:
            print(f"  - {problem}")

    try:
        offset = executor.client.sync_clock()
        print(f"clock offset     {offset:+.1f}s")
    except Exception as exc:
        print(f"clock sync       FAILED ({exc})")
        return 1

    try:
        products = executor.client.get_products(refresh=True)
    except Exception as exc:
        print(f"products         FAILED ({exc})")
        return 1

    print(f"products         {len(products)} live contracts")

    for symbol in ("BTCUSD", "ETHUSD"):
        product = executor.client.find_product(symbol)
        if product:
            print(
                f"  {symbol:8s} -> id {product.get('id')} "
                f"{product.get('symbol')} "
                f"({product.get('contract_type')}, "
                f"lot {sizing.lot_size(product):g}, "
                f"value {product.get('contract_value')} "
                f"{product.get('contract_unit_currency') or ''})"
            )
        else:
            print(f"  {symbol:8s} -> not found (check SYMBOL_MAP)")

    if settings.api_key and settings.api_secret:
        try:
            balance, asset = executor.client.margin_balance(settings.margin_asset)
            print(f"balance          {balance:.2f} {asset}")
            positions = [
                p for p in executor.client.positions() if float(p.get("size") or 0)
            ]
            print(f"open positions   {len(positions)}")
            for position in positions:
                print(
                    f"  product {position.get('product_id')} "
                    f"size {position.get('size')} "
                    f"entry {position.get('entry_price')}"
                )
        except DeltaError as exc:
            print(f"account          FAILED ({exc})")
            return 1
    else:
        print("account          skipped (no DELTA_API_KEY / DELTA_API_SECRET)")

    return 0 if not problems else 2


def process_texts(
    settings: Settings, executor: TradeExecutor, texts: list[str], as_json: bool
) -> int:
    failures = 0

    for text in texts:
        signal = parse(text, settings.symbol_map, settings.default_suffix)

        if signal is None:
            if as_json:
                print(json.dumps({"text": text, "signal": None}))
            else:
                print(f"no trade call: {text.strip()[:100]}")
            continue

        result = executor.handle_message(
            chat_id="cli", message_id=None, text=text, sender_name="cli"
        )

        if as_json:
            print(
                json.dumps(
                    {
                        "text": text,
                        "signal": signal.to_dict(),
                        "result": None
                        if result is None
                        else {
                            "status": result.status,
                            "reason": result.reason,
                            "product": result.product,
                            "size": result.size,
                            "details": result.details,
                        },
                    },
                    indent=2,
                )
            )
        else:
            print(signal.to_dict())
            if result is not None:
                print(result.describe())

        if result is not None and result.status == "failed":
            failures += 1

    return 0 if failures == 0 else 1


def run_listener(settings: Settings, executor: TradeExecutor) -> None:
    from trade_sync.listener import run_bot_listener, run_user_listener

    banner(settings)

    if settings.telegram_mode == "bot":
        run_bot_listener(settings, executor)
    else:
        run_user_listener(settings, executor)


def main() -> int:
    args = parse_args()
    settings = load_settings(args.env, live=args.live)
    setup_logging(settings, args.quiet)
    executor = TradeExecutor(settings, notifier=make_notifier(settings))

    if args.check:
        return cmd_check(settings, executor)

    texts = list(args.message)

    if args.file:
        path = Path(args.file)
        if not path.exists():
            print(f"File not found: {path}", file=sys.stderr)
            return 2
        texts.extend(
            line.strip()
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        )

    if texts:
        banner(settings)
        return process_texts(settings, executor, texts, args.json)

    problems = settings.problems()
    if problems:
        for problem in problems:
            print(f"configuration: {problem}", file=sys.stderr)
        print("Fix .env (see .env.example) before listening.", file=sys.stderr)
        return 2

    run_listener(settings, executor)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
