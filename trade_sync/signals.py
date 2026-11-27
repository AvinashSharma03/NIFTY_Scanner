"""Turn a free-text trade call from a Telegram group into a Signal.

The parser is deliberately conservative: it needs a symbol and a side, and it
drops a signal whose stop or target sits on the wrong side of the entry rather
than "fixing" it. Everything it understood is kept on the Signal so the
executor can log exactly why an order was or was not placed.

Phrasings it handles (see test_trade_sync.py for the full list):

    BTCUSD LONG | Entry: 68,500 | SL 67,800 | TP1 69,200 TP2 70,000
    buy eth above 3500, stop loss 3420, target 3600 / 3680
    SHORT SOL @ 180-182  sl-186  tgt 174
    BTC close all
    1% SL, TP 2%          (percentages are relative to the entry)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable

# --------------------------------------------------------------------------
# Text normalisation and numbers
# --------------------------------------------------------------------------

NUM = r"\d[\d,]*(?:\.\d+)?"

_DASHES = str.maketrans({"\u2013": "-", "\u2014": "-", "\u2212": "-", "\u2012": "-"})


def normalise(text: str) -> str:
    """Uppercase-free clean-up that keeps case so prose words stay visible."""

    cleaned = text.translate(_DASHES)
    cleaned = cleaned.replace("\u20b9", " ").replace("$", " ")
    cleaned = re.sub(r"[\u200b-\u200d\ufeff]", "", cleaned)
    return cleaned


def parse_number(raw: str | None) -> float | None:
    if not raw:
        return None

    value = raw.strip().replace(",", "").replace("_", "").replace(" ", "")

    if not value:
        return None

    multiplier = 1.0
    if value[-1] in "kK":
        multiplier, value = 1_000.0, value[:-1]
    elif value[-1] in "mM":
        multiplier, value = 1_000_000.0, value[:-1]

    try:
        return float(value) * multiplier
    except ValueError:
        return None


# --------------------------------------------------------------------------
# Symbols
# --------------------------------------------------------------------------

# Alias -> base asset. Keep this list to liquid Delta perps; anything else can
# be added with SYMBOL_MAP=BASE=PRODUCT,BASE=PRODUCT in the environment.
BASE_ALIASES = {
    "BTC": "BTC",
    "XBT": "BTC",
    "BITCOIN": "BTC",
    "ETH": "ETH",
    "ETHEREUM": "ETH",
    "SOL": "SOL",
    "XRP": "XRP",
    "BNB": "BNB",
    "DOGE": "DOGE",
    "ADA": "ADA",
    "AVAX": "AVAX",
    "LINK": "LINK",
    "LTC": "LTC",
    "DOT": "DOT",
    "MATIC": "MATIC",
    "POL": "POL",
    "TRX": "TRX",
    "SHIB": "SHIB",
    "PEPE": "PEPE",
    "TON": "TON",
    "NEAR": "NEAR",
    "ATOM": "ATOM",
    "SUI": "SUI",
    "APT": "APT",
    "ARB": "ARB",
    "OP": "OP",
    "INJ": "INJ",
    "FIL": "FIL",
    "UNI": "UNI",
    "AAVE": "AAVE",
    "BCH": "BCH",
    "ETC": "ETC",
    "PAXG": "PAXG",
    "GOLD": "PAXG",
    "XAU": "PAXG",
}

_PAIR_RE = re.compile(
    r"\b([A-Z]{2,10})\s*[-/]?\s*(?:USDT|USDC|USD|PERP|PERPETUAL|-PERP)\b"
)
_BARE_TICKER_RE = re.compile(r"\b([A-Z]{2,10})[-/]?USDT?\b")


def base_asset(text: str) -> str | None:
    """Return the base asset the message is about, if any."""

    upper = text.upper()

    for match in _PAIR_RE.finditer(upper):
        token = match.group(1)
        if token in BASE_ALIASES:
            return BASE_ALIASES[token]

    for match in _BARE_TICKER_RE.finditer(upper):
        token = match.group(1)
        if token in BASE_ALIASES:
            return BASE_ALIASES[token]

    # Fall back to a standalone ticker, preferring the first mention so that
    # "BTC leads, ETH lags" maps to BTC.
    for match in re.finditer(r"\b([A-Z]{2,10})\b", upper):
        token = match.group(1)
        if token in BASE_ALIASES:
            return BASE_ALIASES[token]

    return None


# --------------------------------------------------------------------------
# Signal model
# --------------------------------------------------------------------------

# A tiny epsilon for float comparisons on prices.
_EPS = 1e-9


@dataclass
class Signal:
    symbol: str          # Delta product symbol, e.g. BTCUSD
    base: str            # base asset, e.g. BTC
    side: str            # "buy" or "sell" (empty for a close-only signal)
    action: str          # "open" | "close"
    entry: float | None = None
    entry_low: float | None = None
    entry_high: float | None = None
    stop: float | None = None
    targets: list[float] = field(default_factory=list)
    stop_pct: float | None = None
    target_pct: list[float] = field(default_factory=list)
    confidence: float = 0.0
    notes: list[str] = field(default_factory=list)
    raw: str = ""

    @property
    def is_open(self) -> bool:
        return self.action == "open"

    @property
    def risk_reward(self) -> float | None:
        if self.entry is None or self.stop is None or not self.targets:
            return None

        risk = abs(self.entry - self.stop)
        reward = abs(self.targets[0] - self.entry)

        return round(reward / risk, 2) if risk > _EPS else None

    def problems(self) -> list[str]:
        """Reasons this signal must not be traded as written."""

        issues: list[str] = []

        if not self.symbol:
            issues.append("no symbol")

        if self.action == "open":
            if self.side not in ("buy", "sell"):
                issues.append("no side (long/short/buy/sell)")

            if self.entry is not None and self.stop is not None:
                if self.side == "buy" and self.stop >= self.entry:
                    issues.append(
                        f"stop {self.stop:g} is not below the long entry "
                        f"{self.entry:g}"
                    )
                if self.side == "sell" and self.stop <= self.entry:
                    issues.append(
                        f"stop {self.stop:g} is not above the short entry "
                        f"{self.entry:g}"
                    )

            if self.entry is not None:
                for target in self.targets:
                    if self.side == "buy" and target <= self.entry:
                        issues.append(
                            f"target {target:g} is below the long entry"
                        )
                    if self.side == "sell" and target >= self.entry:
                        issues.append(
                            f"target {target:g} is above the short entry"
                        )

        return issues

    def fingerprint(self) -> str:
        parts = [
            self.symbol,
            self.action,
            self.side,
            "" if self.entry is None else f"{self.entry:.8g}",
            "" if self.stop is None else f"{self.stop:.8g}",
            "|".join(f"{t:.8g}" for t in self.targets),
        ]
        return ":".join(parts)

    def to_dict(self) -> dict:
        data = {
            "symbol": self.symbol,
            "base": self.base,
            "side": self.side,
            "action": self.action,
            "entry": self.entry,
            "entry_low": self.entry_low,
            "entry_high": self.entry_high,
            "stop": self.stop,
            "targets": self.targets,
            "stop_pct": self.stop_pct,
            "target_pct": self.target_pct,
            "confidence": self.confidence,
            "risk_reward": self.risk_reward,
            "notes": self.notes,
        }
        return data


# --------------------------------------------------------------------------
# Patterns
# --------------------------------------------------------------------------

_SIDE_LONG = re.compile(r"\b(long|buy|buying|bullish|longs?|accumulate)\b", re.I)
_SIDE_SHORT = re.compile(r"\b(short|sell|selling|bearish|shorts?)\b", re.I)

_CLOSE_RE = re.compile(
    r"\b(close|exit|square\s*off|squareoff|book\s*(?:profit|profits|loss)|"
    r"book\s*it|fully\s*exit|all\s*out|cover)\b",
    re.I,
)

# "1) entry..." labels are stripped so the label does not hide the number.
_LABEL_NORMALISERS = (
    (re.compile(r"\b(t)\s*\.?\s*p\s*\.?\s*(\d)\b", re.I), r"tp\2"),
    (re.compile(r"\btarget\s*(\d)\b", re.I), r"tp\1"),
    (re.compile(r"\btgt\s*(\d)\b", re.I), r"tp\1"),
    (re.compile(r"\bt\s*(\d)\b", re.I), r"tp\1"),
)

_ENTRY_RE = re.compile(
    r"\b(?:entry(?:\s*price)?|entered|enter|buy|sell|long|short)"
    # Allow the asset between the side word and the price: "buy eth above 3500".
    r"(?:\s+(?:the\s+|at\s+)?[a-zA-Z]{2,12}){0,2}"
    r"\s*(?:at|above|below|around|near|cmp|@|:|=|-)?\s*"
    r"(" + NUM + r")"
    r"(?:\s*(?:-|to)\s*(" + NUM + r"))?",
    re.I,
)

_AT_RE = re.compile(r"(?:@|around|near|cmp|current\s*price)\s*(" + NUM + r")", re.I)

_SL_RE = re.compile(
    r"\b(?:sl|s\.l|stoploss|stop\s*loss|stop|slp)"
    r"\s*(?:at|is|of|below|above|near|around|:|-|=|@)?\s*"
    r"(" + NUM + r")\s*(%)?",
    re.I,
)

_TP_RE = re.compile(
    r"\b(?:tp(\d(?![.\d]))?|target|tgt|take\s*profit)"
    r"\s*(?:at|is|of|near|around|:|-|=|@)?\s*"
    r"(" + NUM + r")\s*(%)?",
    re.I,
)

_ENTRY_KEYWORDS = re.compile(r"\b(entry|enter|buy|sell|long|short|cmp)\b", re.I)

# A second target written without its own label: "target 3600 / 3680".
_TP_EXTRA_RE = re.compile(r"^\s*(?:/|,|\+|&|and)\s*(" + NUM + r")\s*(%)?", re.I)


def _label_start(text: str) -> int:
    """Where the signal-relevant part of the message starts."""

    match = _ENTRY_KEYWORDS.search(text)
    return match.start() if match else 0


def _side(text: str) -> str | None:
    """Pick the side from the earliest decisive keyword."""

    long_match = _SIDE_LONG.search(text)
    short_match = _SIDE_SHORT.search(text)

    if long_match and short_match:
        if long_match.start() == short_match.start():
            return "buy" if long_match.group(0).lower().startswith("l") else "sell"
        return "buy" if long_match.start() < short_match.start() else "sell"

    if long_match:
        return "buy"
    if short_match:
        return "sell"
    return None


def _dedupe(values: Iterable[float]) -> list[float]:
    out: list[float] = []
    for value in values:
        if all(abs(value - seen) > 1e-9 for seen in out):
            out.append(value)
    return out


def parse(
    text: str,
    symbol_map: dict[str, str] | None = None,
    default_suffix: str = "USD",
) -> Signal | None:
    """Parse one message. Returns None when it is not a trade call at all."""

    if not text or not text.strip():
        return None

    body = normalise(text)

    for pattern, replacement in _LABEL_NORMALISERS:
        body = pattern.sub(replacement, body)

    base = base_asset(body)
    if not base:
        return None

    overrides = {k.upper(): v for k, v in (symbol_map or {}).items()}
    symbol = overrides.get(base, f"{base}{default_suffix}")

    action = "close" if _CLOSE_RE.search(body) else "open"
    side = _side(body)

    # A "close" message may omit the side; that is what the open position gives
    # us at execution time.
    if action == "close" and side is None:
        return Signal(
            symbol=symbol,
            base=base,
            side="",
            action="close",
            confidence=1.0,
            raw=text.strip(),
        )

    if side is None:
        return None

    notes: list[str] = []
    start = _label_start(body)

    entry: float | None = None
    entry_low = entry_high = None

    entry_match = _ENTRY_RE.search(body)
    if entry_match:
        first = parse_number(entry_match.group(1))
        second = parse_number(entry_match.group(2))
        if first is not None:
            if second is not None and abs(second - first) > 1e-9:
                entry_low, entry_high = sorted((first, second))
                entry = (first + second) / 2.0
                notes.append("entry range averaged")
            else:
                entry = first
    else:
        at_match = _AT_RE.search(body)
        if at_match:
            entry = parse_number(at_match.group(1))

    stop: float | None = None
    stop_pct: float | None = None
    sl_match = _SL_RE.search(body)
    if sl_match:
        value = parse_number(sl_match.group(1))
        if value is not None:
            if sl_match.group(2):
                stop_pct = value
            else:
                stop = value

    targets: list[float] = []
    target_pct: list[float] = []
    for tp_match in _TP_RE.finditer(body):
        # Skip the entry keyword being read as a target keyword ("buy 100").
        value = parse_number(tp_match.group(2))
        if value is None:
            continue
        if tp_match.group(3):
            target_pct.append(value)
        else:
            targets.append(value)

        # "target 3600 / 3680" and "tp 3600, 3680" style extra levels.
        tail = body[tp_match.end():]
        for _ in range(2):
            extra = _TP_EXTRA_RE.match(tail)
            if not extra:
                break
            extra_value = parse_number(extra.group(1))
            if extra_value is None:
                break
            if extra.group(2):
                target_pct.append(extra_value)
            else:
                targets.append(extra_value)
            tail = tail[extra.end():]

    targets = _dedupe(targets)
    target_pct = _dedupe(target_pct)

    # Percentages are relative to the entry, which must therefore be known.
    if entry is not None:
        direction = 1.0 if side == "buy" else -1.0
        if stop is None and stop_pct is not None:
            stop = entry * (1.0 - direction * stop_pct / 100.0)
            notes.append(f"stop from {stop_pct:g}%")

        if target_pct and not targets:
            targets = [entry * (1.0 + direction * pct / 100.0) for pct in target_pct]
            notes.append("targets from percentages")
    elif stop_pct is not None or target_pct:
        notes.append("ignored percentage stop/target without an entry")

    # Ignore a target that is actually the stop's number repeated.
    if stop is not None:
        targets = [t for t in targets if abs(t - stop) > 1e-9]

    confidence = 0.0
    if base:
        confidence += 0.35
    if side:
        confidence += 0.35
    if entry is not None:
        confidence += 0.2
    if stop is not None or targets:
        confidence += 0.1

    signal = Signal(
        symbol=symbol,
        base=base,
        side=side,
        action=action,
        entry=entry,
        entry_low=entry_low,
        entry_high=entry_high,
        stop=stop,
        targets=targets[:3],
        stop_pct=stop_pct,
        target_pct=target_pct,
        confidence=round(min(confidence, 1.0), 2),
        notes=notes,
        raw=text.strip(),
    )

    # A call with no numbers at all (e.g. "BTC looking weak") is chatter.
    if signal.action == "open" and signal.entry is None and not (
        signal.stop or signal.targets
    ):
        return None

    return signal


def parse_many(
    messages: Iterable[str], symbol_map: dict[str, str] | None = None
) -> list[Signal]:
    """Parse a batch, dropping anything that is not a signal."""

    out: list[Signal] = []
    for message in messages:
        signal = parse(message, symbol_map)
        if signal is not None:
            out.append(signal)
    return out
