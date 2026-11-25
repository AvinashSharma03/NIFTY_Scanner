"""
Chapters 9 and 10 three-stick patterns.

Source: Russell Rhoads, Candlestick Charting For Dummies (2008).

Every pattern here spans three sessions. Rhoads numbers them day one, two and
three, and calls the third the day the pattern is completed. As in the
single- and double-stick modules, each column is True on that *third* day,
because that is the session whose close completes the pattern and the only one
a trader could act on.

Geometry only. Whether the pattern appears in the trend the book requires is
decided in market_context/pattern_context.py:

    bullish reversal       needs a downtrend to reverse
    bullish continuation   needs the uptrend it confirms
    bearish reversal       needs an uptrend to reverse
    bearish continuation   needs the downtrend it confirms

Naming note: Chapter 9 adds a three-stick "bullish doji star" (down day, doji
gapping below, white recovery day), which is a different pattern from the
two-stick "bullish doji star" in Chapter 7. The three-stick versions here are
called Bullish_Triple_Doji_Star / Bearish_Triple_Doji_Star.

Book inconsistencies left visible rather than silently resolved:

* Chapter 10's bearish squeeze alert says the first day "has to be a down day"
  in the identification paragraph, but both of its examples (Figures 10-17 and
  10-18) open with an up day in an uptrend. The bullish squeeze alert in
  Chapter 9 is the mirror, with a down day first. This module follows the
  examples and requires an up day for the bearish version.
* The book gives no percentages for a "small" star body, how much ground the
  third day must recover, or how alike the two side-by-side candles must be.
  Those are configurable implementation choices, marked below.
"""

import pandas as pd

from patterns.candle_utils import add_candle_metrics


DEFAULT_CONFIG = {
    # How many sessions form the "same chart" baseline for a long candle,
    # and how many times the median body a candle must cover to count. Same
    # definition as the Chapter 5 and Chapter 7-8 modules.
    "long_body_lookback": 20,
    "long_body_multiplier": 1.2,

    # Doji body ceiling, matching the other modules.
    "doji_body_ratio": 0.10,

    # Book: the second day of a morning star or evening star is "almost a
    # doji", and the abandoned baby's middle candle is "smaller than the other
    # two". Our ceiling for those bodies, as a share of the day's range.
    "small_body_ratio": 0.30,

    # Book: the second day of the three outside up closes "near the day's
    # high". We allow an upper wick of up to 20% of the range.
    "close_near_extreme_ratio": 0.20,

    # Book: the third day of the side-by-side white lines "basically covers
    # the same ground as the second day". Our tolerance for both the open and
    # the close, as a share of the second day's range.
    "side_by_side_tolerance_ratio": 0.35,
}


BULLISH_REVERSAL = [
    "Bullish_Three_Inside_Up",
    "Bullish_Three_Outside_Up",
    "Bullish_Three_White_Soldiers",
    "Bullish_Morning_Star",
    "Bullish_Triple_Doji_Star",
    "Bullish_Abandoned_Baby",
    "Bullish_Squeeze_Alert",
]

BULLISH_CONTINUATION = [
    "Bullish_Side_By_Side_White_Lines",
    "Bullish_Side_By_Side_Black_Lines",
    "Bullish_Upside_Tasuki_Gap",
    "Bullish_Upside_Gap_Filled",
]

BEARISH_REVERSAL = [
    "Bearish_Three_Inside_Down",
    "Bearish_Three_Outside_Down",
    "Bearish_Three_Black_Crows",
    "Bearish_Evening_Star",
    "Bearish_Triple_Doji_Star",
    "Bearish_Abandoned_Baby",
    "Bearish_Squeeze_Alert",
]

BEARISH_CONTINUATION = [
    "Bearish_Side_By_Side_Black_Lines",
    "Bearish_Side_By_Side_White_Lines",
    "Bearish_Downside_Tasuki_Gap",
    "Bearish_Downside_Gap_Filled",
]

ALL_TRIPLE_PATTERNS = (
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


def detect_triple_patterns(df, config=None):
    """
    Add Chapter 9 and 10 pattern columns.

    Each column is True on the third and final day of the pattern.
    """

    cfg = dict(DEFAULT_CONFIG)
    if config:
        cfg.update(config)

    df = add_candle_metrics(df)

    o, h, l, c = df["Open"], df["High"], df["Low"], df["Close"]

    # Day one (two sessions back) and day two (one session back).
    d1o, d1h, d1l, d1c = o.shift(2), h.shift(2), l.shift(2), c.shift(2)
    d2o, d2h, d2l, d2c = o.shift(1), h.shift(1), l.shift(1), c.shift(1)

    body_ratio = df["Body"] / df["Range"].where(df["Range"] > 0)
    upper_ratio = df["Upper_Wick"] / df["Range"].where(df["Range"] > 0)

    d1_body_ratio = body_ratio.shift(2)
    d2_body_ratio = body_ratio.shift(1)
    d2_upper_ratio = upper_ratio.shift(1)

    long_body = _long_candles(df, cfg)
    d1_long = long_body.shift(2).fillna(False).astype(bool)
    d2_long = long_body.shift(1).fillna(False).astype(bool)

    d1_range = d1h - d1l
    d2_range = d2h - d2l

    d1_bull = d1c > d1o
    d1_bear = d1c < d1o
    d2_bull = d2c > d2o
    d2_bear = d2c < d2o
    cur_bull = c > o
    cur_bear = c < o

    d1_inside = (d2h < d1h) & (d2l > d1l)
    d2_inside = (h < d2h) & (l > d2l)

    # Body inside the previous day's body, used by the three inside patterns.
    # The book only demands an inside day, so the second day's colour is free.
    d2_body_inside_d1_up = (
        (d2o > d1o) & (d2o < d1c) & (d2c > d1o) & (d2c < d1c)
    )
    d2_body_inside_d1_down = (
        (d2o > d1c) & (d2o < d1o) & (d2c > d1c) & (d2c < d1o)
    )

    # --- Bullish reversal patterns (Chapter 9) ---------------------------
    # Book: first day is a long black candle, second day is an inside day,
    # third day is an up day closing above the first day's open.
    df["Bullish_Three_Inside_Up"] = (
        d1_long
        & d1_bear
        & d1_inside
        & d2_body_inside_d1_down
        & cur_bull
        & (c > d1o)
    )

    # Book: first day is a down day, the second opens with a gap down and is
    # an outside day that closes above the first day's open near its high, and
    # the third day closes above the second day's high.
    df["Bullish_Three_Outside_Up"] = (
        d1_bear
        & (d2o < d1c)
        & (d2h > d1h)
        & (d2l < d1l)
        & (d2c > d1o)
        & d2_bull
        & d2_long
        & (d2_upper_ratio <= cfg["close_near_extreme_ratio"])
        & cur_bull
        & (c > d2h)
    )

    # Book: three consecutive up days, each day's open, high, low and close
    # above the previous day's corresponding level.
    df["Bullish_Three_White_Soldiers"] = (
        d1_bull
        & d2_bull
        & cur_bull
        & (d2o > d1o)
        & (d2h > d1h)
        & (d2l > d1l)
        & (d2c > d1c)
        & (o > d2o)
        & (h > d2h)
        & (l > d2l)
        & (c > d2c)
    )

    # Book: down day, a second day that gaps below it with a very tight range,
    # then a bullish third day that recovers the first day's close. The doji
    # version differs only in the second day's body.
    #
    # The book says the star "starts with a gap opening" but, unlike the
    # abandoned baby, does not require its whole range to sit below the first
    # day's low. A lower open than the first day's close is our reading.
    df["Bullish_Morning_Star"] = (
        d1_bear
        & (d2o < d1c)
        & (d2_body_ratio > cfg["doji_body_ratio"])
        & (d2_body_ratio <= cfg["small_body_ratio"])
        & cur_bull
        & (c > d1c)
    )

    df["Bullish_Triple_Doji_Star"] = (
        d1_bear
        & (d2o < d1c)
        & (d2_body_ratio <= cfg["doji_body_ratio"])
        & cur_bull
        & (c > d1c)
    )

    # Book: a bearish first day, a small second day that gaps below it and
    # stays there, and a third day that gaps above the second day.
    df["Bullish_Abandoned_Baby"] = (
        d1_bear
        & (d2h < d1l)
        & (d2_body_ratio <= cfg["small_body_ratio"])
        & (l > d2h)
        & cur_bull
        & (c > d1c)
    )

    # Book: a down day, then two consecutive inside days. The second and third
    # days may be up or down; only the inside days and the contracting ranges
    # that form the triangle matter.
    df["Bullish_Squeeze_Alert"] = (
        d1_bear
        & d1_inside
        & d2_inside
        & (d1_range > d2_range)
        & (d2_range > df["Range"])
    )

    # --- Bullish continuation patterns (Chapter 9) -----------------------
    # Book: a long white day, then a gap up and two white days covering the
    # same ground, without retracing to the first day's high.
    side_by_side_tol = cfg["side_by_side_tolerance_ratio"] * d2_range

    df["Bullish_Side_By_Side_White_Lines"] = (
        d1_long
        & d1_bull
        & (d2l > d1h)
        & d2_bull
        & (l > d1h)
        & cur_bull
        & ((o - d2o).abs() <= side_by_side_tol)
        & ((c - d2c).abs() <= side_by_side_tol)
    )

    # Book: the same shape, but the second and third days are black. The third
    # opens higher, like the second, and the gap stays intact.
    df["Bullish_Side_By_Side_Black_Lines"] = (
        d1_long
        & d1_bull
        & (d2l > d1h)
        & d2_bear
        & (l > d1h)
        & cur_bear
        & (o > d2o)
    )

    # Book: white day, a gap up and a higher close, then a down day that opens
    # in the second day's range and trades into the gap without filling it.
    df["Bullish_Upside_Tasuki_Gap"] = (
        d1_long
        & d1_bull
        & (d2l > d1h)
        & d2_bull
        & (d2c > d1c)
        & cur_bear
        & (o <= d2h)
        & (o >= d2l)
        & (l > d1h)
    )

    # Book: white day, a gap up on the second day, then a down day that closes
    # the gap without violating the first day's low.
    df["Bullish_Upside_Gap_Filled"] = (
        d1_long
        & d1_bull
        & (d2l > d1h)
        & d2_bull
        & cur_bear
        & (c <= d1h)
        & (l > d1l)
    )

    # --- Bearish reversal patterns (Chapter 10) --------------------------
    # Book: an up day, an inside day, then a down day that violates the first
    # day's low.
    df["Bearish_Three_Inside_Down"] = (
        d1_bull
        & d1_inside
        & d2_body_inside_d1_up
        & cur_bear
        & (c < d1l)
    )

    # Book: an up day, then a gap-up outside day that closes below the first
    # day's close, then a day with every level below the second day's.
    df["Bearish_Three_Outside_Down"] = (
        d1_bull
        & (d2o > d1h)
        & (d2h > d1h)
        & (d2l < d1l)
        & d2_bear
        & (d2c < d1c)
        & cur_bear
        & (o < d2o)
        & (h < d2h)
        & (l < d2l)
        & (c < d2c)
    )

    # Book: three down days in a row, each day's open, high, low and close
    # below the previous day's corresponding level.
    df["Bearish_Three_Black_Crows"] = (
        d1_bear
        & d2_bear
        & cur_bear
        & (d2o < d1o)
        & (d2h < d1h)
        & (d2l < d1l)
        & (d2c < d1c)
        & (o < d2o)
        & (h < d2h)
        & (l < d2l)
        & (c < d2c)
    )

    # Book mirror of the morning star: up day, a tight second day gapping
    # above it, then a down day that closes the gap. Same "gap opening"
    # reading as the morning star.
    df["Bearish_Evening_Star"] = (
        d1_bull
        & (d2o > d1c)
        & (d2_body_ratio > cfg["doji_body_ratio"])
        & (d2_body_ratio <= cfg["small_body_ratio"])
        & cur_bear
        & (c < d1c)
    )

    df["Bearish_Triple_Doji_Star"] = (
        d1_bull
        & (d2o > d1c)
        & (d2_body_ratio <= cfg["doji_body_ratio"])
        & cur_bear
        & (c < d1c)
    )

    # Book mirror of the bullish abandoned baby.
    df["Bearish_Abandoned_Baby"] = (
        d1_bull
        & (d2l > d1h)
        & (d2_body_ratio <= cfg["small_body_ratio"])
        & (h < d2l)
        & cur_bear
        & (c < d1c)
    )

    # Book: the mirror of the bullish squeeze alert. See the module docstring
    # for the book's contradictory "down day" wording.
    df["Bearish_Squeeze_Alert"] = (
        d1_bull
        & d1_inside
        & d2_inside
        & (d1_range > d2_range)
        & (d2_range > df["Range"])
    )

    # --- Bearish continuation patterns (Chapter 10) ----------------------
    # Book: a long black day, then two black days that each gap lower.
    df["Bearish_Side_By_Side_Black_Lines"] = (
        d1_long
        & d1_bear
        & (d2h < d1l)
        & d2_bear
        & (h < d2l)
        & cur_bear
    )

    # Book: the same shape with white second and third days that never reach
    # the first day's low, so the gap stays open.
    df["Bearish_Side_By_Side_White_Lines"] = (
        d1_long
        & d1_bear
        & (d2h < d1l)
        & d2_bull
        & (h < d1l)
        & (o < d2o)
        & cur_bull
    )

    # Book: black day, a gap down and a lower close, then an up day that
    # closes above the second day's high but stays inside the gap.
    df["Bearish_Downside_Tasuki_Gap"] = (
        d1_long
        & d1_bear
        & (d2h < d1l)
        & d2_bear
        & (d2c < d1c)
        & cur_bull
        & (c > d2h)
        & (c < d1l)
    )

    # Book: black day, a gap down on the second day, then a lower open that
    # rallies to fill the gap but stalls in the lower half of the first day.
    d1_mid = (d1h + d1l) / 2

    df["Bearish_Downside_Gap_Filled"] = (
        d1_long
        & d1_bear
        & (d2h < d1l)
        & d2_bear
        & (o < d2c)
        & (h >= d1l)
        & (c >= d1l)
        & (c <= d1_mid)
    )

    # Three-day reference levels, for invalidation stops and diagnostics.
    df["First_Open"] = d1o
    df["First_High"] = d1h
    df["First_Low"] = d1l
    df["First_Close"] = d1c
    df["Second_Open"] = d2o
    df["Second_High"] = d2h
    df["Second_Low"] = d2l
    df["Second_Close"] = d2c

    df["Triple_Patterns"] = df[ALL_TRIPLE_PATTERNS].apply(
        lambda row: "|".join(name for name in ALL_TRIPLE_PATTERNS if row[name]),
        axis=1,
    )

    return df


# The failure level the book names for each pattern, as a column to read on the
# completing day. Where the book offers a choice, the one it says it prefers in
# its own trading is used.
INVALIDATION_COLUMN = {
    "Bullish_Three_Inside_Up": "Second_Low",
    "Bullish_Three_Outside_Up": "Second_Low",
    "Bullish_Three_White_Soldiers": "Second_Low",
    "Bullish_Morning_Star": "Low",
    "Bullish_Triple_Doji_Star": "Low",
    "Bullish_Abandoned_Baby": "Low",
    "Bullish_Squeeze_Alert": "First_Low",
    "Bullish_Side_By_Side_White_Lines": "First_Low",
    "Bullish_Side_By_Side_Black_Lines": "First_Low",
    "Bullish_Upside_Tasuki_Gap": "First_Low",
    "Bullish_Upside_Gap_Filled": "First_Low",
    "Bearish_Three_Inside_Down": "First_High",
    "Bearish_Three_Outside_Down": "Second_High",
    "Bearish_Three_Black_Crows": "First_High",
    "Bearish_Evening_Star": "High",
    "Bearish_Triple_Doji_Star": "High",
    "Bearish_Abandoned_Baby": "High",
    "Bearish_Squeeze_Alert": "First_High",
    "Bearish_Side_By_Side_Black_Lines": "First_High",
    "Bearish_Side_By_Side_White_Lines": "First_High",
    "Bearish_Downside_Tasuki_Gap": "First_High",
    "Bearish_Downside_Gap_Filled": "First_High",
}


def scan_triple_patterns(df, config=None):
    """
    Return every detected three-stick pattern as one row, dated on its
    completing day, with the two setup days, its direction and the book's
    failure level.
    """

    df = detect_triple_patterns(df, config=config)

    rows = []

    for pattern in ALL_TRIPLE_PATTERNS:

        hits = df[df[pattern]]
        bullish = pattern.startswith("Bullish")
        level_column = INVALIDATION_COLUMN[pattern]

        for date, candle in hits.iterrows():

            position = df.index.get_loc(date)

            rows.append(
                {
                    "Signal_Date": date,
                    "Pattern": pattern,
                    "Direction": "Bullish" if bullish else "Bearish",
                    "First_Date": df.index[position - 2],
                    "First_Open": candle["First_Open"],
                    "First_Close": candle["First_Close"],
                    "First_High": candle["First_High"],
                    "First_Low": candle["First_Low"],
                    "Second_Date": df.index[position - 1],
                    "Second_Open": candle["Second_Open"],
                    "Second_Close": candle["Second_Close"],
                    "Second_High": candle["Second_High"],
                    "Second_Low": candle["Second_Low"],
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
        "First_Date",
        "First_Open",
        "First_Close",
        "First_High",
        "First_Low",
        "Second_Date",
        "Second_Open",
        "Second_Close",
        "Second_High",
        "Second_Low",
        "Signal_Open",
        "Signal_High",
        "Signal_Low",
        "Signal_Close",
        "Invalidation_Level",
    ]

    return pd.DataFrame(rows, columns=columns)
