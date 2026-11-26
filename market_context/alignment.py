"""Backdrop checks for a candle that has already closed.

The digest answers one question on top of pattern detection: does the
environment agree with the shape? Two cheap, point-in-time sources are used,
both already carried by the project:

* Macro - India VIX, USD/INR and Brent, the three series ``event_study``
  merges into the history. Each is scored +1 (supportive for Indian
  equities), 0 (neutral) or -1 (headwind), so the result is a lean across
  three factors, not a probability.
* Higher timeframes - the weekly and monthly bias ``timeframe_context``
  already attaches to every session, plus the move of the last *completed*
  higher-timeframe bar.

Nothing here changes detection, the setups, or the backtest.
"""

from __future__ import annotations

import pandas as pd

from market_context.timeframe_context import TIMEFRAMES, resample_ohlc


VIX_SESSIONS = 5
VIX_MOVE = 0.05
FX_MOVE = 0.015
OIL_MOVE = 0.08
LOOKBACK = 20

LEAN_WORDS = {1: "supportive", 0: "neutral", -1: "headwind"}

# Bars used for the momentum reading of a higher timeframe.
HTF_MOMENTUM = {"Weekly": 4, "Monthly": 3}


def _number(row, key):
    """Float from a row, or None when the column is missing or empty."""

    if key not in row.index:
        return None

    value = row.get(key)

    if value is None or pd.isna(value):
        return None

    return float(value)


def _change(series, position, sessions):
    """Percent change over ``sessions``, or None when history is short."""

    if series is None or position - sessions < 0:
        return None

    prior = series.iloc[position - sessions]
    current = series.iloc[position]

    if pd.isna(prior) or pd.isna(current) or prior == 0:
        return None

    return float(current / prior - 1)


def _ordinal(percentile):
    """81st pct from a 0..1 rank, or an empty string."""

    if percentile is None:
        return ""

    rank = int(round(percentile * 100))
    suffix = (
        "th"
        if 10 <= rank % 100 <= 20
        else {1: "st", 2: "nd", 3: "rd"}.get(rank % 10, "th")
    )

    return f"{rank}{suffix} pct"


def _factor(name, detail, lean):
    text = f"{name} {detail} — {LEAN_WORDS[lean]}"

    return {
        "name": name,
        "detail": detail,
        "lean": lean,
        "text": text,
    }


def _headline(score):
    if score >= 2:
        return "Supportive"
    if score == 1:
        return "Mildly supportive"
    if score == 0:
        return "Neutral"
    if score == -1:
        return "Mild headwind"
    return "Headwind"


def macro_read(df, session):
    """Score the three macro factors for one completed session.

    Returns a dict with the per-factor lines, the summed ``score`` (-3..+3,
    positive meaning supportive for Indian equities) and a ``label``.
    """

    row = df.loc[session]
    position = df.index.get_loc(session)

    factors = []

    vix = _number(row, "VIX_Close")

    if vix is not None:

        change = _change(df.get("VIX_Close"), position, VIX_SESSIONS)
        details = []

        if change is not None:
            details.append(f"{change * 100:+.1f}% {VIX_SESSIONS}d")

        rank = _ordinal(_number(row, "VIX_Percentile"))

        if rank:
            details.append(rank)

        detail = f"{vix:,.2f}"

        if details:
            detail += " (" + " · ".join(details) + ")"

        lean = 0

        if change is not None:
            if change <= -VIX_MOVE:
                lean = 1
            elif change >= VIX_MOVE * 1.6:
                lean = -1

        factors.append(_factor("India VIX", detail, lean))

    fx = _number(row, "INR_Close")

    if fx is not None:

        change = _change(df.get("INR_Close"), position, LOOKBACK)
        detail = f"{fx:,.2f}"

        if change is not None:
            detail += f" ({change * 100:+.1f}% {LOOKBACK}d)"

        # A falling USD/INR is a stronger rupee, which is supportive.
        lean = 0

        if change is not None:
            if change <= -FX_MOVE:
                lean = 1
            elif change >= FX_MOVE:
                lean = -1

        factors.append(_factor("USD/INR", detail, lean))

    oil = _number(row, "Brent_Close")

    if oil is not None:

        change = _change(df.get("Brent_Close"), position, LOOKBACK)
        detail = f"{oil:,.2f}"

        if change is not None:
            detail += f" ({change * 100:+.1f}% {LOOKBACK}d)"

        # India imports most of its crude, so a spike is a headwind.
        lean = 0

        if change is not None:
            if change <= -OIL_MOVE:
                lean = 1
            elif change >= OIL_MOVE:
                lean = -1

        factors.append(_factor("Brent", detail, lean))

    score = sum(factor["lean"] for factor in factors)

    return {
        "factors": factors,
        "lines": [factor["text"] for factor in factors],
        "score": score,
        "supportive": sum(1 for factor in factors if factor["lean"] > 0),
        "headwinds": sum(1 for factor in factors if factor["lean"] < 0),
        "count": len(factors),
        "label": _headline(score) if factors else "Unavailable",
    }


def _bias(df, session, label):
    column = f"HTF_{label}_Bias"

    if column not in df.columns:
        return None

    value = df.at[session, column]

    if value is None or pd.isna(value):
        return None

    return str(value)


def _completed_momentum(df, rule, bars):
    """Move over ``bars`` fully closed higher-timeframe bars."""

    series = resample_ohlc(df, rule)

    if series.empty:
        return None

    # An unfinished week/month is labelled with a future period end, so drop
    # it: this reading should only use bars that have actually closed.
    last = pd.Timestamp(series.index[-1]).normalize()
    session = pd.Timestamp(df.index[-1]).normalize()

    if last > session:
        series = series.iloc[:-1]

    if len(series) <= bars:
        return None

    prior = series["Close"].iloc[-1 - bars]
    current = series["Close"].iloc[-1]

    if pd.isna(prior) or prior == 0 or pd.isna(current):
        return None

    return float(current / prior - 1)


def htf_read(df, session):
    """Weekly and monthly bias plus the last closed bar's move."""

    part = df.loc[:session]

    result = {"weekly": None, "monthly": None, "text": ""}
    bits = []

    for label in ("Weekly", "Monthly"):

        bias = _bias(part, session, label)
        result[label.lower()] = bias

        if bias is None:
            continue

        text = f"{label} {bias}"
        move = _completed_momentum(
            part, TIMEFRAMES[label], HTF_MOMENTUM[label]
        )

        if move is not None:
            text += f" ({move * 100:+.1f}% last closed)"

        bits.append(text)

    result["text"] = " · ".join(bits)

    return result


def aligns_with(direction, bias):
    """True/False when both sides have a direction, None when they do not."""

    if direction not in ("Bullish", "Bearish"):
        return None

    if bias not in ("Bullish", "Bearish"):
        return None

    return direction == bias


def macro_aligns(direction, macro):
    """True when the macro lean points the same way as the setup."""

    if direction not in ("Bullish", "Bearish") or not macro.get("score"):
        return None

    supportive_for_longs = macro["score"] > 0

    return supportive_for_longs if direction == "Bullish" else not supportive_for_longs
