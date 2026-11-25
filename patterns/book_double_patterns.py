"""
Chapters 7 and 8 double-stick patterns.

Source: Russell Rhoads, Candlestick Charting For Dummies (2008).

Every pattern here spans two sessions. Rhoads calls the first the setup day
and the second the signal day, and every column this module adds is True on
the *signal* day, because that is the session whose close completes the
pattern and the only one a trader could act on.

Geometry only, as in the single-stick modules. Two things are deliberately
not decided here:

* Whether the pattern appears in the trend the book requires (reversal
  patterns need a trend to reverse, continuation patterns need the trend they
  confirm). market_context/pattern_context.py gates that.
* Confirmation and failure levels. evaluation/confirmation.py handles the
  patterns the book gives an explicit confirmation rule for.

"Long" candle: Chapter 5 defines a long candle as long "compared to other
candlesticks on the same chart", so length is measured against the trailing
median body rather than a fixed number.

Neck line naming: the book's "on neck" is a close at the setup day's close
and its "in neck" a little below it. Nison-style references instead place
on-neck near the setup day's low and in-neck near its close. This module
follows the book.
"""

import pandas as pd

from patterns.candle_utils import add_candle_metrics


DEFAULT_CONFIG = {
    # How many sessions form the "same chart" baseline for a long candle,
    # and how many times the median body a candle must cover to count.
    "long_body_lookback": 20,
    "long_body_multiplier": 1.2,

    # Doji body ceiling, matching the single-stick modules.
    "doji_body_ratio": 0.10,

    # Book: closes "equal or nearly equal" (meeting lines, neck lines) and
    # opens "equal or almost equal" (separating lines). Expressed as a share
    # of the setup day's range.
    "near_equal_ratio": 0.10,
    "near_open_ratio": 0.05,

    # Chapters 7 and 8 each describe a two-candle shape that closes back at
    # the setup day's close: the meeting line (a reversal, both candles long)
    # and the neck line (a continuation, whose signal is the weak rebound).
    # The book lets the neck line's signal be "long or short", which makes the
    # two geometries identical whenever that signal is long. Standard
    # references (Chart-Formations, Bulkowski) separate them by body size: a
    # meeting line is two sizeable counterattacking candles, an in-neck is a
    # short candle that fails to recover the close. Our choice, not the book's:
    # a long signal belongs to the meeting line, not the neck line.
    "neck_line_requires_short_signal": True,

    # Book: the piercing line and the dark cloud cover close past the middle
    # of the setup day's real body. The book says "well within"; 50% is the
    # conventional reading.
    "penetration_ratio": 0.50,

    # Inverted hammer as a shape: long upper wick, almost no lower wick, body
    # sitting in the lower half of the range. Our numbers; the book draws the
    # shape but gives no percentages.
    "inverted_hammer_upper_ratio": 0.50,
    "inverted_hammer_lower_ratio": 0.15,
    "inverted_hammer_body_top_ratio": 0.50,

    # Book: the thrusting line closes "near the day's low". We allow a wick of
    # up to 20% of the range at that end.
    "close_near_extreme_ratio": 0.20,

    # Index points treated as equal.
    "tolerance": 0.05,
}


BULLISH_REVERSAL = [
    "Bullish_Engulfing",
    "Bullish_Harami",
    "Bullish_Harami_Cross",
    "Bullish_Inverted_Hammer",
    "Bullish_Doji_Star",
    "Bullish_Meeting_Line",
    "Bullish_Piercing_Line",
]

BULLISH_CONTINUATION = [
    "Bullish_Thrusting_Line",
    "Bullish_Separating_Lines",
    "Bullish_Neck_Line",
]

BEARISH_REVERSAL = [
    "Bearish_Engulfing",
    "Bearish_Harami",
    "Bearish_Harami_Cross",
    "Bearish_Inverted_Hammer",
    "Bearish_Doji_Star",
    "Bearish_Meeting_Line",
    "Bearish_Piercing_Line",
]

BEARISH_CONTINUATION = [
    "Bearish_Thrusting_Line",
    "Bearish_Separating_Lines",
    "Bearish_Neck_Line",
]

ALL_DOUBLE_PATTERNS = (
    BULLISH_REVERSAL + BULLISH_CONTINUATION + BEARISH_REVERSAL + BEARISH_CONTINUATION
)

# Which environment the book requires for each group.
REQUIRED_ENVIRONMENT = {
    **{name: "Bearish" for name in BULLISH_REVERSAL},
    **{name: "Bullish" for name in BULLISH_CONTINUATION},
    **{name: "Bullish" for name in BEARISH_REVERSAL},
    **{name: "Bearish" for name in BEARISH_CONTINUATION},
}


def _long_candles(df, cfg):
    """Body at least `multiplier` x the median body of the preceding sessions."""

    baseline = (
        df["Body"]
        .rolling(cfg["long_body_lookback"], min_periods=5)
        .median()
        .shift(1)
    )

    long_body = df["Body"] >= cfg["long_body_multiplier"] * baseline

    return long_body.fillna(False).astype(bool)


def detect_double_patterns(df, config=None):
    """
    Add Chapter 7 and 8 pattern columns.

    Each column is True on the signal day, i.e. the session that completes the
    two-day pattern.
    """

    cfg = dict(DEFAULT_CONFIG)
    if config:
        cfg.update(config)

    tol = cfg["tolerance"]

    df = add_candle_metrics(df)

    o, h, l, c = df["Open"], df["High"], df["Low"], df["Close"]

    po, ph, pl, pc = o.shift(1), h.shift(1), l.shift(1), c.shift(1)

    prev_body = df["Body"].shift(1)
    prev_range = df["Range"].shift(1)
    prev_mid = (po + pc) / 2

    last = prev_range * cfg["near_equal_ratio"]
    near_band = last.clip(lower=tol)

    near_equal = (c - pc).abs() <= near_band
    near_open = (o - po).abs() <= (prev_range * cfg["near_open_ratio"]).clip(lower=tol)

    long_body = _long_candles(df, cfg)
    prev_long = long_body.shift(1).fillna(False).astype(bool)

    is_bullish = c > o
    is_bearish = c < o
    prev_bullish = pc > po
    prev_bearish = pc < po

    body_ratio = df["Body"] / df["Range"].where(df["Range"] > 0)
    upper_ratio = df["Upper_Wick"] / df["Range"].where(df["Range"] > 0)
    lower_ratio = df["Lower_Wick"] / df["Range"].where(df["Range"] > 0)
    body_high = df[["Open", "Close"]].max(axis=1)

    is_doji = body_ratio <= cfg["doji_body_ratio"]

    # Inverted hammer shape: the hammer's mirror. The book draws a long upper
    # wick with the small body at the bottom of the range; the body's colour
    # is not part of the definition.
    inverted_hammer = (
        (df["Range"] > 0)
        & (upper_ratio >= cfg["inverted_hammer_upper_ratio"])
        & (df["Upper_Wick"] >= 2 * df["Body"].clip(lower=tol))
        & (lower_ratio <= cfg["inverted_hammer_lower_ratio"])
        & (body_high <= l + cfg["inverted_hammer_body_top_ratio"] * df["Range"])
    )

    # Book: inside day for the haramis. High lower than the setup high, low
    # higher than the setup low.
    inside_day = (h < ph) & (l > pl)
    prev_smaller_body = df["Body"] < prev_body

    # --- Bullish reversal patterns ---------------------------------------
    df["Bullish_Engulfing"] = (
        prev_bearish & is_bullish & (h > ph) & (l < pl) & (c > po) & (o < pc)
    )

    # A harami cross is its own pattern, so the plain harami excludes a doji
    # signal day rather than reporting the same two sessions twice.
    df["Bullish_Harami"] = (
        prev_long
        & prev_bearish
        & inside_day
        & is_bullish
        & ~is_doji
        & (o > pc)
        & (c < po)
        & prev_smaller_body
    )

    df["Bullish_Harami_Cross"] = (
        prev_long & prev_bearish & inside_day & is_doji & (o > pc) & (c < po)
    )

    # Book: setup day is a down day, signal day is the inverted hammer.
    df["Bullish_Inverted_Hammer"] = prev_bearish & inverted_hammer

    # Book: gap down between the setup candle and the doji, so the doji trades
    # entirely outside the setup day's range.
    df["Bullish_Doji_Star"] = (
        prev_long & prev_bearish & is_doji & (h < pl)
    )

    # Book: closes equal or nearly equal, with a gap down opening.
    df["Bullish_Meeting_Line"] = (
        prev_long & prev_bearish & is_bullish & long_body & (o < pl) & near_equal
    )

    # Book: signal opens below the setup low, then closes past the middle of
    # the setup day's body without engulfing it.
    df["Bullish_Piercing_Line"] = (
        prev_long
        & prev_bearish
        & is_bullish
        & long_body
        & (o < pl)
        & (c > pc + cfg["penetration_ratio"] * (po - pc))
        & (c < po)
    )

    # --- Bullish continuation patterns -----------------------------------
    # Book: setup is a long white candle, the signal gaps up and closes in the
    # upper half of the setup candle but near its own low.
    df["Bullish_Thrusting_Line"] = (
        prev_long
        & prev_bullish
        & is_bearish
        & (o > ph)
        & (c > prev_mid)
        & (lower_ratio <= cfg["close_near_extreme_ratio"])
    )

    df["Bullish_Separating_Lines"] = (
        prev_bearish & is_bullish & near_open
    )

    on_neck = (
        prev_long
        & prev_bullish
        & is_bearish
        & (o > ph)
        & ((c - pc).abs() <= near_band)
    )

    in_neck = (
        prev_long
        & prev_bullish
        & is_bearish
        & (o > ph)
        & (c < pc)
        & ((pc - c) <= 2 * near_band)
    )

    df["Bullish_Neck_Line"] = on_neck | in_neck

    # See neck_line_requires_short_signal: a long signal closing at the setup
    # close is the bearish meeting line (a reversal), so do not also report it
    # as a bullish neck line (a continuation). The book describes both.
    if cfg["neck_line_requires_short_signal"]:
        df["Bullish_Neck_Line"] &= ~long_body

    # --- Bearish reversal patterns ---------------------------------------
    df["Bearish_Engulfing"] = (
        prev_bullish & is_bearish & (h > ph) & (l < pl) & (o > pc) & (c < po)
    )

    df["Bearish_Harami"] = (
        prev_long
        & prev_bullish
        & inside_day
        & is_bearish
        & ~is_doji
        & (o < pc)
        & (c > po)
        & prev_smaller_body
    )

    df["Bearish_Harami_Cross"] = (
        prev_long & prev_bullish & inside_day & is_doji & (o < pc) & (c > po)
    )

    df["Bearish_Inverted_Hammer"] = prev_bullish & inverted_hammer

    df["Bearish_Doji_Star"] = prev_long & prev_bullish & is_doji & (l > ph)

    df["Bearish_Meeting_Line"] = (
        prev_long & prev_bullish & is_bearish & long_body & (o > ph) & near_equal
    )

    # Book: the dark cloud cover opens above the setup high and closes below
    # the middle of the setup day's body, without closing beneath its low.
    df["Bearish_Piercing_Line"] = (
        prev_long
        & prev_bullish
        & is_bearish
        & long_body
        & (o > ph)
        & (c < pc - cfg["penetration_ratio"] * (pc - po))
        & (c > pl)
    )

    # --- Bearish continuation patterns -----------------------------------
    df["Bearish_Thrusting_Line"] = (
        prev_long
        & prev_bearish
        & is_bullish
        & (o < pl)
        & (c < prev_mid)
    )

    df["Bearish_Separating_Lines"] = (
        prev_bullish & is_bearish & near_open
    )

    bear_on_neck = (
        prev_long
        & prev_bearish
        & is_bullish
        & (o < pl)
        & ((c - pc).abs() <= near_band)
    )

    bear_in_neck = (
        prev_long
        & prev_bearish
        & is_bullish
        & (o < pl)
        & (c > pc)
        & ((c - pc) <= 2 * near_band)
    )

    df["Bearish_Neck_Line"] = bear_on_neck | bear_in_neck

    # Mirror of the bullish case: a long signal here is the bullish meeting
    # line, not the bearish neck line. See neck_line_requires_short_signal.
    if cfg["neck_line_requires_short_signal"]:
        df["Bearish_Neck_Line"] &= ~long_body

    # The book calls the neck line the more bullish (or, for the bearish
    # version, more bearish) reading of the same two sessions as the thrusting
    # line, so the neck line takes precedence when both match.
    df["Bullish_Thrusting_Line"] &= ~df["Bullish_Neck_Line"]
    df["Bearish_Thrusting_Line"] &= ~df["Bearish_Neck_Line"]

    # Setup-day values, handy for invalidation levels and diagnostics.
    df["Setup_Open"] = po
    df["Setup_High"] = ph
    df["Setup_Low"] = pl
    df["Setup_Close"] = pc
    df["Setup_Body_Mid"] = prev_mid

    df["Double_Patterns"] = df[ALL_DOUBLE_PATTERNS].apply(
        lambda row: "|".join(name for name in ALL_DOUBLE_PATTERNS if row[name]),
        axis=1,
    )

    return df


# The failure level the book names for each pattern, as a column to read on
# the signal-day row. Where the book offers a choice, the one it says it
# prefers in its own trading is used.
INVALIDATION_COLUMN = {
    "Bullish_Engulfing": "Setup_Low",
    "Bullish_Harami": "Open",
    "Bullish_Harami_Cross": "Setup_Close",
    "Bullish_Inverted_Hammer": "Low",
    "Bullish_Doji_Star": "Low",
    "Bullish_Meeting_Line": "Open",
    "Bullish_Piercing_Line": "Low",
    "Bullish_Thrusting_Line": "Setup_Low",
    "Bullish_Separating_Lines": "Setup_Low",
    "Bullish_Neck_Line": "Low",
    "Bearish_Engulfing": "Open",
    "Bearish_Harami": "High",
    "Bearish_Harami_Cross": "Setup_High",
    "Bearish_Inverted_Hammer": "Open",
    "Bearish_Doji_Star": "High",
    "Bearish_Meeting_Line": "High",
    "Bearish_Piercing_Line": "High",
    "Bearish_Thrusting_Line": "High",
    "Bearish_Separating_Lines": "High",
    "Bearish_Neck_Line": "Setup_High",
}


def scan_double_patterns(df, config=None):
    """
    Return every detected double-stick pattern as one row, dated on its signal
    day, with the setup day, its direction and the book's failure level.
    """

    df = detect_double_patterns(df, config=config)

    rows = []

    for pattern in ALL_DOUBLE_PATTERNS:

        hits = df[df[pattern]]
        bullish = pattern.startswith("Bullish")
        level_column = INVALIDATION_COLUMN[pattern]

        for date, candle in hits.iterrows():

            rows.append(
                {
                    "Signal_Date": date,
                    "Pattern": pattern,
                    "Direction": "Bullish" if bullish else "Bearish",
                    "Setup_Date": df.index[df.index.get_loc(date) - 1],
                    "Setup_Open": candle["Setup_Open"],
                    "Setup_Close": candle["Setup_Close"],
                    "Setup_High": candle["Setup_High"],
                    "Setup_Low": candle["Setup_Low"],
                    "Signal_Open": candle["Open"],
                    "Signal_High": candle["High"],
                    "Signal_Low": candle["Low"],
                    "Signal_Close": candle["Close"],
                    "Invalidation_Level": candle[level_column],
                }
            )

    columns = [
        "Signal_Date",
        "Pattern",
        "Direction",
        "Setup_Date",
        "Setup_Open",
        "Setup_Close",
        "Setup_High",
        "Setup_Low",
        "Signal_Open",
        "Signal_High",
        "Signal_Low",
        "Signal_Close",
        "Invalidation_Level",
    ]

    if not rows:
        return pd.DataFrame(columns=columns)

    result = pd.DataFrame(rows, columns=columns)
    return result.sort_values(["Signal_Date", "Pattern"]).reset_index(drop=True)
