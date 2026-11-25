"""Compose the daily NIFTY digest.

This adds no new analysis. It runs the existing pattern, context, confluence
and trend-dynamics stack on the completed daily candle and turns the result
into a short, readable Telegram message.
"""

from __future__ import annotations

import logging
from html import escape

import pandas as pd

from backtest.event_study import add_macro_context, collect_signals
from evaluation.indicator_confluence import add_confluence
from market_context.trend_dynamics import add_trend_dynamics


HORIZON = 5
MAX_SETUPS = 6
TREND_LABELS = ("2W", "1M", "3M", "6M")

logger = logging.getLogger(__name__)


def prepare_frame(df):
    """Run the same stack the backtest uses, without look-ahead changes."""

    df = add_confluence(df)
    df = add_trend_dynamics(df)

    try:
        df = add_macro_context(df)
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


def _setup_lines(df, session, stats):
    """Format today's qualified setups with risk level and history."""

    signals = collect_signals(df)
    todays = [signal for signal in signals if signal["Signal_Date"] == session]

    if not todays:
        return ["No qualified setups on this candle."]

    lines = []
    by_pattern = _stats_index(stats)

    for signal in todays[:MAX_SETUPS]:

        pattern = signal["Pattern"]
        direction = signal["Direction"]
        family = signal["Family"]
        level = signal["Invalidation"]

        line = (
            f"• <b>{escape(pattern)}</b> — {direction} {family}"
            f" · fail {level:,.2f}"
        )

        line += f"\n  {_stat_text(by_pattern.get(pattern))}"

        agreement = []

        if signal.get("HTF_Weekly_Agree"):
            agreement.append("W ✓")
        if signal.get("HTF_Monthly_Agree"):
            agreement.append("M ✓")

        if agreement:
            line += " · " + " ".join(agreement)

        count = df.at[session, f"{pattern}_Indicator_Count"] if (
            f"{pattern}_Indicator_Count" in df.columns
        ) else None

        if count is not None and pd.notna(count):
            line += f" · confirmations {int(count)}"

        lines.append(line)

    if len(todays) > MAX_SETUPS:
        lines.append(f"…and {len(todays) - MAX_SETUPS} more setup(s).")

    return lines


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


def build_message(df, stats, session, stale=False):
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

    lines = []

    if stale:
        lines.append("⚠️ <i>Data refresh failed; using cached prices.</i>\n")

    lines.append(f"<b>NIFTY 50 · {session:%a, %d %b %Y}</b>")
    lines.append(f"Close <b>{close:,.2f}</b>  {change_text}")
    lines.append(f"Range {low:,.2f} – {high:,.2f}")

    lines.append("\n<b>Daily trend</b>")
    lines.append(_trend_text(row))
    lines.append(
        f"Pattern context (prior close): "
        f"<b>{escape(str(row.get('Market_Environment', 'n/a')))}</b>"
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
        lines.append(f"Dynamics: <b>{escape(dynamics)}</b>")

    lines.append("\n<b>Setups on this candle</b>")
    lines.extend(_setup_lines(df, session, stats))

    lines.append("\n<b>Worth noting</b>")
    lines.extend(f"• {escape(note)}" for note in _interesting_notes(df, session, row))

    lines.append(
        f"\n<i>Yahoo Finance ^NSEI · {len(df):,} sessions. "
        "Failure levels are the book's pattern stops. Not investment advice.</i>"
    )

    return "\n".join(lines)
