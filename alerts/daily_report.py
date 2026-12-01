"""Compose the post-close NIFTY digest.

The analysis is the existing pattern, context, confluence and trend stack run
on the completed daily candle. This module turns the result into a short
Telegram message and adds only the backdrop read: whether the macro factors
and the higher timeframes agree with the shape that just formed.

Patterns are reported *as they form*. A hammer or hanging man is only
confirmed by the next session's open, which does not exist yet when this runs
at 15:30 IST, so those setups are labelled "awaits next open" instead of
being dropped.
"""

from __future__ import annotations

import logging

import pandas as pd

from backtest.event_study import add_macro_context
from evaluation.confirmation import (
    add_hammer_hanging_man_confirmation,
    add_inverted_hammer_confirmation,
)
from evaluation.indicator_confluence import add_confluence
from market_context.alignment import (
    aligns_with,
    htf_read,
    macro_aligns,
    macro_read,
)
from market_context.sectors import sector_read
from market_context.timeframe_context import SETUP_DIRECTION
from market_context.trend_dynamics import add_trend_dynamics
from patterns.book_double_patterns import INVALIDATION_COLUMN as DOUBLE_INVALIDATION
from patterns.book_patterns import detect_book_patterns
from patterns.book_triple_patterns import INVALIDATION_COLUMN as TRIPLE_INVALIDATION


HORIZON = 5
MAX_SETUPS = 4
TREND_LABELS = ("2W", "1M", "3M", "6M")

# The book's next-session confirmation for the Chapter 6 shapes.
CONFIRMATIONS = {
    "Hammer_Setup": "Hammer_Confirmed",
    "Hanging_Man_Setup": "Hanging_Man_Confirmed",
    "Bullish_Inverted_Hammer_Setup": "Bullish_Inverted_Hammer_Confirmed",
    "Bearish_Inverted_Hammer_Setup": "Bearish_Inverted_Hammer_Confirmed",
}

# Chapter 5 single-stick shapes. The specific marubozu variant is named
# instead of the generic one, and a long candle is only mentioned when no
# marubozu already covers it.
CANDLE_SHAPES = (
    ("White_Marubozu_Full", "White marubozu (full)"),
    ("White_Marubozu_Closing", "White marubozu (closing)"),
    ("White_Marubozu_Opening", "White marubozu (opening)"),
    ("Black_Marubozu_Full", "Black marubozu (full)"),
    ("Black_Marubozu_Closing", "Black marubozu (closing)"),
    ("Black_Marubozu_Opening", "Black marubozu (opening)"),
    ("Dragonfly_Doji", "Dragonfly doji"),
    ("Gravestone_Doji", "Gravestone doji"),
    ("Long_White_Candle", "Long white candle"),
    ("Long_Black_Candle", "Long black candle"),
    ("Long_Legged_Doji", "Long-legged doji"),
    ("Spinning_Top", "Spinning top"),
    ("Regular_Doji", "Doji"),
)

# Setups whose failure level is not in a pattern module.
LEVELS = {
    "Hammer_Setup": "Low",
    "Hanging_Man_Setup": "High",
    "Bullish_Belt_Hold_Setup": "Low",
    "Bearish_Belt_Hold_Setup": "High",
}

LEVELS.update(
    {f"{pattern}_Setup": column for pattern, column in DOUBLE_INVALIDATION.items()}
)
LEVELS.update(
    {f"{pattern}_Setup": column for pattern, column in TRIPLE_INVALIDATION.items()}
)

logger = logging.getLogger(__name__)


def prepare_frame(df, refresh_macro=False):
    """Run the same stack the backtest uses, without look-ahead changes."""

    df = add_confluence(df)
    # Chapter 5 single-stick shapes are geometry only, so they are never
    # gated by the trend environment and need their own detector.
    df = detect_book_patterns(df)
    # Confirmation columns only read the next session; they are needed to say
    # whether a shape formed today still waits for the next open.
    df = add_hammer_hanging_man_confirmation(df)
    df = add_inverted_hammer_confirmation(df)
    df = add_trend_dynamics(df)

    try:
        df = add_macro_context(
            df, config={"macro_refresh": bool(refresh_macro)}
        )
    except Exception:
        # Macro context is descriptive here; a stale or missing CSV must not
        # stop the daily alert.
        logger.warning("Macro context unavailable", exc_info=True)

    return df


def _stats_index(stats):
    """Map pattern name to its unconditional 5-day row."""

    if stats is None or stats.empty:
        return {}

    subset = stats[
        (stats["Horizon"] == HORIZON) & (stats["Slice"] == "All")
    ]
    subset = subset[subset["Pattern"] != "__ALL__"]

    return {
        row["Pattern"]: row
        for _, row in subset.drop_duplicates("Pattern").iterrows()
    }


def _stat_text(row):
    """One-line historical record, or a clear 'no stats' note."""

    if row is None:
        return "no stored stats"

    trades = int(row["Trades"])
    average = float(row["Avg_Net_%"])
    profit_factor = row.get("Profit_Factor")

    text = f"5d hist {average:+.2f}% (n={trades}"

    if pd.notna(profit_factor):
        text += f", PF {float(profit_factor):.2f}"

    text += ")"

    if trades < 5:
        text += " · small sample"

    return text


def _trend_text(row):
    return " · ".join(
        f"{label} {row.get(f'Trend_{label}', 'n/a')}"
        for label in TREND_LABELS
    )


def _ma_text(row):
    close = row.get("Close")
    fast = row.get("SMA_10")
    slow = row.get("SMA_20")

    if pd.isna(fast) or pd.isna(slow):
        return "Moving averages: not enough history"

    price_side = "above" if close > fast else "below"
    stack_side = "above" if fast > slow else "below"

    return f"Price {price_side} SMA10; SMA10 {stack_side} SMA20"


def _dynamics_text(row):
    dynamics = row.get("Trend_Dynamics", "Steady")

    if dynamics == "Sudden_Acceleration":
        direction = str(row.get("Acceleration_Direction", "")).lower()
        return f"Sudden acceleration {direction}".strip()

    if dynamics == "Sudden_Reversal":
        flip = row.get("Trend_Flip", "")
        return f"Sudden reversal{f' to {str(flip).lower()}' if flip else ''}"

    if row.get("Recent_Sudden_Reversal"):
        sessions = row.get("Sessions_Since_Sudden_Reversal")
        if pd.notna(sessions):
            return f"Sudden reversal {int(sessions)} session(s) ago"

    flip = row.get("Trend_Flip", "")
    if flip:
        return f"Trend flip to {str(flip).lower()}"

    return ""


def _direction(row, column, pattern):
    """Direction of a setup column, or an empty string when it has none."""

    named = row.get(f"{column}_Direction")

    if isinstance(named, str) and named:
        return named

    if pattern.startswith("Bullish_"):
        return "Bullish"

    if pattern.startswith("Bearish_"):
        return "Bearish"

    return SETUP_DIRECTION.get(column, "")


def _level(row, column, pattern, direction):
    """The book's failure level, falling back to the signal candle's extreme."""

    level_column = LEVELS.get(column)

    if level_column in row.index:
        value = row.get(level_column)
        if pd.notna(value):
            return float(value)

    # A bullish signal dies when its low breaks; a bearish one at its high.
    if direction == "Bullish":
        return float(row["Low"]) if pd.notna(row.get("Low")) else None

    if direction == "Bearish":
        return float(row["High"]) if pd.notna(row.get("High")) else None

    return None


def _confirmation(df, session, column):
    """Whether a setup still waits for its next-session confirmation."""

    confirmed = CONFIRMATIONS.get(column)

    if not confirmed or confirmed not in df.columns:
        return ""

    position = df.index.get_loc(session)

    if position == len(df) - 1:
        return "awaits next open"

    return "confirmed" if bool(df[confirmed].iloc[position]) else "unconfirmed"


def _forming_setups(df, session):
    """Every setup that fired on this candle, most confirmed first."""

    row = df.loc[session]
    entries = []

    for column in df.columns:

        if not column.endswith("_Setup"):
            continue

        value = row.get(column)

        if value is None or pd.isna(value) or not bool(value):
            continue

        pattern = column[: -len("_Setup")]
        direction = _direction(row, column, pattern)
        count = row.get(f"{pattern}_Indicator_Count")

        entries.append(
            {
                "pattern": pattern,
                "direction": direction,
                "level": _level(row, column, pattern, direction),
                "confirmations": int(count) if pd.notna(count) else None,
                "confirmation": _confirmation(df, session, column),
            }
        )

    entries.sort(
        key=lambda entry: (
            entry["confirmations"] if entry["confirmations"] is not None else -1
        ),
        reverse=True,
    )

    return entries


def _candle_text(row, skip=()):
    """The single-stick shape on this candle, if there is one."""

    found = []

    for column, label in CANDLE_SHAPES:

        # Already reported as a setup on this candle; do not name it twice.
        if column in skip:
            continue

        # A doji setup already named the shape; the generic doji adds nothing.
        if column == "Regular_Doji" and any("Doji" in name for name in skip):
            continue

        value = row.get(column)

        if value is None or pd.isna(value) or not bool(value):
            continue

        # A marubozu is a long candle too; report the sharper name only.
        if column.startswith("Long_") and found:
            continue

        # Every doji variant is also a regular doji (small body), so a named
        # variant suppresses the generic one.
        if column == "Regular_Doji" and any(
            "doji" in label.lower() for label in found
        ):
            continue

        found.append(label)

    return " · ".join(found)


def _setup_lines(setups, stats, row=None):
    """Format today's setups with risk level and history."""

    if not setups:
        lines = ["No trend-gated setup on this candle."]
        candle = _candle_text(row) if row is not None else ""
        if candle:
            lines.append(f"Candle: {candle}")
        return lines

    lines = []
    by_pattern = _stats_index(stats)

    for entry in setups[:MAX_SETUPS]:

        name = entry["pattern"].replace("_", " ")
        direction = entry["direction"] or "context only"

        line = f"• <b>{name}</b> — {direction}"

        if entry["level"] is not None:
            line += f" · fail {entry['level']:,.2f}"

        tail = [_stat_text(by_pattern.get(entry["pattern"]))]

        if entry["confirmation"]:
            tail.append(entry["confirmation"])

        if entry["confirmations"] is not None:
            tail.append(f"confirmations {entry['confirmations']}")

        line += "\n  " + " · ".join(tail)

        lines.append(line)

    if len(setups) > MAX_SETUPS:
        lines.append(f"…and {len(setups) - MAX_SETUPS} more setup(s).")

    shown = {entry["pattern"] for entry in setups}
    candle = _candle_text(row, skip=shown) if row is not None else ""
    if candle:
        lines.append(f"Candle: {candle}")

    return lines


def _symbol(verdict, available=True):
    """Tick, cross, or the word for a backdrop with no lean."""

    if verdict is None:
        return "neutral" if available else "n/a"

    return "✓" if verdict else "✗"


def _read_text(setups, macro, htf):
    """One line: direction, then whether the backdrop agrees with it."""

    if not setups:
        return f"No directional setup · macro {macro['label'].lower()}"

    primary = setups[0]
    direction = primary["direction"]

    if direction not in ("Bullish", "Bearish"):
        return f"Context shape only · macro {macro['label'].lower()}"

    checks = [macro_aligns(direction, macro)]
    tags = ["macro " + _symbol(checks[0], available=bool(macro["count"]))]

    for label, bias in (("W", htf["weekly"]), ("M", htf["monthly"])):
        verdict = aligns_with(direction, bias)
        checks.append(verdict)
        tags.append(f"{label} " + _symbol(verdict, available=bias is not None))

    known = [check for check in checks if check is not None]
    agreed = sum(1 for check in known if check)
    verdict = (
        f"backdrop {agreed} of {len(known)} agree"
        if known
        else "backdrop neutral"
    )

    name = primary["pattern"].replace("_", " ").lower()

    # "Bearish Harami" would otherwise read "Bearish bearish harami".
    for prefix in ("bullish ", "bearish "):
        if name.startswith(prefix):
            name = name[len(prefix):]
            break

    return f"<b>{direction}</b> {name} · {verdict}: " + " · ".join(tags)


def _interesting_notes(df, session, row):
    """Short observations a human would want flagged on a daily chart."""

    notes = []

    rsi = row.get("RSI_14")
    rsi_state = row.get("RSI_State", "Neutral")

    if rsi_state in ("Overbought", "Oversold") and pd.notna(rsi):
        notes.append(f"RSI {float(rsi):.1f} — {str(rsi_state).lower()}")

    stoch_state = row.get("Stoch_State", "Neutral")

    if stoch_state in ("Overbought", "Oversold"):
        k = row.get("Stoch_K")
        d = row.get("Stoch_D")
        if pd.notna(k) and pd.notna(d):
            notes.append(
                f"Stochastics {float(k):.0f}/{float(d):.0f} — "
                f"{str(stoch_state).lower()}"
            )

    band = row.get("BB_Position", "Inside")

    if band == "Above_Upper":
        notes.append("Closed above the upper Bollinger band")
    elif band == "Below_Lower":
        notes.append("Closed below the lower Bollinger band")

    dynamics = _dynamics_text(row)
    if dynamics:
        notes.append(dynamics)

    close = row.get("Close")
    position = df.index.get_loc(session)

    if position > 0 and pd.notna(close):

        prior_high = df["High"].rolling(20).max().shift(1).iloc[position]
        prior_low = df["Low"].rolling(20).min().shift(1).iloc[position]

        if pd.notna(prior_high) and close > prior_high:
            notes.append("Closed above the prior 20-session high")
        elif pd.notna(prior_low) and close < prior_low:
            notes.append("Closed below the prior 20-session low")

        returns = df["Close"].pct_change()
        sigma = returns.rolling(20).std().shift(1).iloc[position]
        day_return = returns.iloc[position]

        if pd.notna(sigma) and sigma > 0 and pd.notna(day_return):
            z_score = day_return / sigma
            if abs(z_score) >= 2:
                notes.append(
                    f"{abs(day_return) * 100:.2f}% move "
                    f"({abs(z_score):.1f}× 20-session sigma)"
                )

    short_term = {row.get("Trend_2W"), row.get("Trend_1M")}
    medium_term = row.get("Trend_3M")

    if medium_term == "Sideways" and "Bullish" in short_term:
        notes.append("Short-term bullish inside a sideways 3-month trend")
    elif medium_term == "Sideways" and "Bearish" in short_term:
        notes.append("Short-term bearish inside a sideways 3-month trend")

    if not notes:
        notes.append("Nothing unusual beyond the trend read.")

    return notes


def build_message(
    df, stats, session, stale=False, sector_refresh=False, late=False
):
    """Return the complete HTML message for one completed session."""

    session = pd.Timestamp(session)
    row = df.loc[session]
    position = df.index.get_loc(session)

    close = float(row["Close"])
    high = float(row["High"])
    low = float(row["Low"])

    if position > 0:
        previous = float(df["Close"].iloc[position - 1])
        change = close - previous
        change_pct = change / previous * 100
        arrow = "▲" if change > 0 else "▼" if change < 0 else "■"
        change_text = f"{arrow} {change:+,.2f} ({change_pct:+.2f}%)"
    else:
        change_text = "first session in the series"

    setups = _forming_setups(df, session)

    try:
        macro = macro_read(df, session)
        htf = htf_read(df, session)
    except Exception:
        logger.warning("Backdrop read unavailable", exc_info=True)
        macro = {"lines": [], "label": "Unavailable", "supportive": 0, "count": 0}
        htf = {"weekly": None, "monthly": None, "text": ""}

    try:
        sector = sector_read(session, df, refresh=sector_refresh)
    except Exception:
        logger.warning("Sector read unavailable", exc_info=True)
        sector = {"available": False, "lines": [], "rows": []}

    lines = []

    if stale:
        lines.append("⚠️ <i>Data refresh failed; using cached prices.</i>\n")

    if late:
        lines.append(
            "⚠️ <i>Late digest: this session's alert was missed when it "
            "closed, so it is going out now.</i>\n"
        )

    lines.append(f"<b>NIFTY 50 · {session:%a, %d %b %Y}</b>")
    lines.append(f"Close <b>{close:,.2f}</b>  {change_text}")
    lines.append(f"Range {low:,.2f} – {high:,.2f}")

    lines.append("\n<b>Read</b>")
    lines.append(_read_text(setups, macro, htf))

    lines.append("\n<b>Daily trend</b>")
    lines.append(_trend_text(row))
    lines.append(
        f"Pattern context (prior close): "
        f"<b>{row.get('Market_Environment', 'n/a')}</b>"
    )
    lines.append(_ma_text(row))

    rsi = row.get("RSI_14")
    k = row.get("Stoch_K")
    d = row.get("Stoch_D")

    if pd.notna(rsi):
        indicator_line = f"RSI {float(rsi):.1f} {row.get('RSI_State', '')}"

        if pd.notna(k) and pd.notna(d):
            indicator_line += (
                f" · Stochastics {float(k):.0f}/{float(d):.0f} "
                f"{row.get('Stoch_State', '')}"
            )

        lines.append(indicator_line)

    dynamics = _dynamics_text(row)
    if dynamics:
        lines.append(f"Dynamics: <b>{dynamics}</b>")

    lines.append("\n<b>Patterns forming today</b>")
    lines.extend(_setup_lines(setups, stats, row))

    lines.append("\n<b>Macro backdrop</b>")

    if macro["lines"]:
        lines.append(
            f"<b>{macro['label']}</b> — {macro['supportive']} of "
            f"{macro['count']} factors supportive"
        )
        lines.extend(macro["lines"])
    else:
        lines.append("Macro series unavailable this run.")

    if htf["text"]:
        lines.append(f"\n<b>Higher timeframes</b>")
        lines.append(htf["text"])

    if sector.get("available") and sector.get("lines"):
        lines.append("\n<b>Sector pulse</b> (1D / 1M)")
        lines.extend(sector["lines"])

    lines.append("\n<b>Worth noting</b>")
    lines.extend(f"• {note}" for note in _interesting_notes(df, session, row))

    lines.append(
        f"\n<i>Yahoo Finance ^NSEI · {len(df):,} sessions. "
        "Failure levels are the book's pattern stops. Not investment advice.</i>"
    )

    return "\n".join(lines)
