#!/usr/bin/env python
"""Offline checks for the Telegram -> Delta agent.

Run from the project folder:

    venv\\Scripts\\python.exe test_trade_sync.py

No network, no API keys, no Telegram session: parsing, sizing and the request
signature only.
"""

from __future__ import annotations

import hashlib
import hmac
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from trade_sync.delta import build_signature, dump_body, encode_query  # noqa: E402
from trade_sync.executor import _quantise  # noqa: E402
from trade_sync.signals import normalise, parse, parse_number  # noqa: E402
from trade_sync import sizing  # noqa: E402
from decimal import ROUND_CEILING, ROUND_FLOOR  # noqa: E402

BTC = {
    "id": 27,
    "symbol": "BTCUSD",
    "contract_value": "0.001",
    "contract_value_currency": "BTC",
    "lot_size": "1",
    "tick_size": "0.5",
    "contract_type": "perpetual_futures",
    "underlying_asset_symbol": "BTC",
}

CHECKS = 0


def check(condition, label):
    global CHECKS
    CHECKS += 1
    if not condition:
        raise AssertionError(label)
    print(f"ok  {label}")


def close_to(value, expected, tolerance=1e-6):
    return value is not None and abs(value - expected) <= tolerance


def test_numbers():
    check(parse_number("68,500") == 68500.0, "commas in prices")
    check(parse_number("1,23,456") == 123456.0, "Indian digit grouping")
    check(parse_number("68.5k") == 68500.0, "k suffix")
    check(parse_number("2m") == 2_000_000.0, "m suffix")
    check(parse_number("") is None, "empty number is None")
    check(normalise("68\u201380") == "68-80", "unicode dash normalised")


def test_long_call():
    signal = parse(
        "BTCUSD LONG | Entry: 68,500 | SL 67,800 | TP1 69,200 TP2 70,000"
    )
    check(signal is not None, "long call parsed")
    check(signal.symbol == "BTCUSD", "symbol resolved")
    check(signal.side == "buy", "side buy")
    check(signal.entry == 68500.0, "entry price")
    check(signal.stop == 67800.0, "stop loss")
    check(signal.targets == [69200.0, 70000.0], "two targets in order")
    check(signal.problems() == [], "no validation problems")
    check(signal.confidence >= 0.9, "confidence high")
    check(signal.risk_reward == 1.0, "risk reward 1:1")


def test_sell_call_with_range():
    signal = parse("SHORT SOL @ 180-182 sl-186 tgt 174")
    check(signal is not None, "short with entry range parsed")
    check(signal.base == "SOL", "SOL base")
    check(signal.side == "sell", "side sell")
    check(signal.entry == 181.0, "range averaged")
    check(signal.entry_low == 180.0 and signal.entry_high == 182.0, "range kept")
    check(signal.stop == 186.0, "stop above the short entry")
    check(signal.targets == [174.0], "target below the short entry")
    check(signal.problems() == [], "short call valid")


def test_lowercase_and_words():
    signal = parse("buy eth above 3500, stop loss 3420, target 3600 / 3680")
    check(signal is not None, "lowercase call parsed")
    check(signal.symbol == "ETHUSD", "ETH symbol")
    check(signal.side == "buy", "buy from the word buy")
    check(signal.entry == 3500.0, "entry after 'above'")
    check(signal.stop == 3420.0, "stop loss words")
    check(signal.targets == [3600.0, 3680.0], "slash separated targets")


def test_percent_stop_and_target():
    signal = parse("ETH long entry 3000 sl 1% tp 2%")
    check(signal is not None, "percentage call parsed")
    check(signal.stop_pct == 1.0, "stop percent captured")
    check(close_to(signal.stop, 2970.0), "stop computed from percent")
    check(close_to(signal.targets[0], 3060.0), "target computed from percent")


def test_multiline():
    signal = parse(
        "BTC/USDT Perp\n"
        "Direction: SHORT\n"
        "Entry - 68,500\n"
        "SL - 68,900\n"
        "TP1 - 68,000\n"
        "TP2 - 67,500"
    )
    check(signal is not None, "multiline call parsed")
    check(signal.side == "sell", "SHORT after a Direction label")
    check(signal.entry == 68500.0, "multiline entry")
    check(signal.stop == 68900.0, "multiline stop")
    check(signal.targets == [68000.0, 67500.0], "multiline targets")


def test_close_call():
    signal = parse("BTC close all")
    check(signal is not None, "close call parsed")
    check(signal.action == "close", "action close")
    check(signal.symbol == "BTCUSD", "close symbol")
    check(signal.problems() == [], "close needs no stop")

    signal = parse("book profit in ETH now")
    check(signal is not None and signal.action == "close", "book profit is a close")


def test_junk_is_ignored():
    check(parse("Nifty looking weak today, choppy market") is None, "no symbol")
    check(parse("BTC is looking weak here") is None, "symbol but no side")
    check(parse("gm everyone") is None, "greeting")


def test_bad_stop_rejected():
    signal = parse("BTC long entry 68000 sl 69000 tp 70000")
    check(signal is not None, "call with an inverted stop parses")
    problems = signal.problems()
    check(any("not below" in problem for problem in problems), "inverted stop flagged")

    signal = parse("BTC short entry 68000 sl 67000")
    check(signal is not None, "short with stop below entry parses")
    check(any("not above" in p for p in signal.problems()), "short stop flagged")


def test_symbol_map_override():
    signal = parse("PEPE long entry 0.00001 sl 0.000009 tp 0.000012")
    check(signal is not None and signal.symbol == "PEPEUSD", "default suffix")

    signal = parse(
        "PEPE long entry 0.00001 sl 0.000009 tp 0.000012",
        symbol_map={"PEPE": "1000PEPEUSD"},
    )
    check(signal.symbol == "1000PEPEUSD", "SYMBOL_MAP override applied")


def test_signature():
    expected = hmac.new(
        b"secret",
        b"GET1700000000/v2/positions?product_id=27",
        hashlib.sha256,
    ).hexdigest()
    check(
        build_signature(
            "secret", "GET", "1700000000", "/v2/positions", "?product_id=27", ""
        )
        == expected,
        "GET signature matches the documented prehash",
    )

    body = dump_body({"size": 1, "side": "buy"})
    expected = hmac.new(
        b"secret",
        ("POST1700000000/v2/orders" + body).encode(),
        hashlib.sha256,
    ).hexdigest()
    check(
        build_signature("secret", "POST", "1700000000", "/v2/orders", "", body)
        == expected,
        "POST signature includes the exact JSON body",
    )
    check(body == '{"size":1,"side":"buy"}', "body is compact JSON")
    check(
        encode_query([("product_id", 27), ("page_size", 100)])
        == "?product_id=27&page_size=100",
        "query string order preserved",
    )


def test_risk_sizing():
    plan = sizing.compute(
        balance=10_000,
        price=68_000,
        product=BTC,
        entry=68_000,
        stop=67_800,
        risk_pct=1.0,
        margin_pct=10.0,
        leverage=5.0,
    )
    # 100 of risk / 0.2 per contract (200 points x 0.001 BTC)
    check(plan.contracts == 500, f"risk sizing gives 500 contracts, got {plan.contracts}")
    check(plan.mode == "risk", "risk mode")
    check(close_to(plan.notional, 34_000, 1.0), "notional 34,000")
    check(close_to(plan.margin, 6_800, 1.0), "margin at 5x")


def test_sizing_caps_and_lots():
    plan = sizing.compute(
        balance=10_000,
        price=68_000,
        product={**BTC, "lot_size": "10"},
        entry=68_000,
        stop=67_800,
        risk_pct=1.0,
        margin_pct=10.0,
        leverage=5.0,
        max_notional=5_000,
    )
    check(plan.contracts == 70, f"capped and lot rounded, got {plan.contracts}")
    check(plan.contracts % 10 == 0, "multiple of the lot size")
    check(plan.notional <= 5_000 + 1e-6, "notional cap respected")

    plan = sizing.compute(
        balance=0.5,
        price=68_000,
        product=BTC,
        entry=68_000,
        stop=67_800,
        risk_pct=1.0,
        margin_pct=0,
        leverage=5.0,
    )
    check(plan.contracts == 0 and not plan.ok, "too small is refused, not rounded up")


def test_margin_sizing_without_stop():
    plan = sizing.compute(
        balance=10_000,
        price=68_000,
        product=BTC,
        entry=None,
        stop=None,
        risk_pct=1.0,
        margin_pct=10.0,
        leverage=5.0,
    )
    check(plan.mode == "margin", "no stop falls back to margin sizing")
    check(plan.contracts == 73, f"1000 x 5 / 68 USD per contract, got {plan.contracts}")


def test_blocking():
    reason = sizing.hard_block_reason(
        open_positions=1, max_open_positions=3, hedge=False, existing_size=5
    )
    check(reason is not None and "already open" in reason, "existing position blocks")

    reason = sizing.hard_block_reason(
        open_positions=3, max_open_positions=3, hedge=False, existing_size=0
    )
    check(reason is not None and "limit" in reason, "open position cap blocks")

    check(
        sizing.hard_block_reason(
            open_positions=1, max_open_positions=3, hedge=True, existing_size=5
        )
        is None,
        "hedging allowed when configured",
    )


def test_price_quantise():
    check(_quantise(68500.4, 0.5, ROUND_FLOOR) == 68500.0, "floor to tick")
    check(_quantise(68500.1, 0.5, ROUND_CEILING) == 68500.5, "ceil to tick")
    check(_quantise(1.23456789, 0.0, ROUND_FLOOR) == 1.23456789, "no tick passthrough")


def main():
    tests = [value for name, value in sorted(globals().items()) if name.startswith("test_")]
    for test in tests:
        test()

    print(f"\n{CHECKS} checks passed in {len(tests)} tests")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
