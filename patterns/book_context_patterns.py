"""
Chapter 6 single-stick patterns.

Source: Russell Rhoads, Candlestick Charting For Dummies (2008), Chapter 6.

These patterns only mean something in a market context: a hammer is a hammer
because it appears after a downtrend, and the same candle after an uptrend is
a hanging man. So this module stays geometry only, exactly like
patterns/book_patterns.py, and market_context/pattern_context.py decides
whether the shape appears in a bullish, bearish or range-bound environment.

Confirmation (the next day's open) lives in evaluation/confirmation.py.

Numbers the book does not state are implementation choices, kept in
DEFAULT_CONFIG.
"""

import pandas as pd

from patterns.candle_utils import add_candle_metrics


DEFAULT_CONFIG = {
    # Book: a doji has an open and close that are equal, or "very near each
    # other". The book insists the dragonfly and gravestone be exact; for the
    # others we allow a body of up to 10% of the range.
    "doji_body_ratio": 0.10,

    # Book: a spinning top has a "small body". It gives no number, so 30% of
    # the range is our ceiling.
    "small_body_ratio": 0.30,

    # Book: a long legged doji has "very long wicks on each end". Each wick
    # must therefore be a large share of the range; 35% of the range per side.
    "long_legged_wick_ratio": 0.35,

    # Book: the body should appear "close to the center" of the range. We
    # allow the body's midpoint to sit 15% of the range either side of centre.
    "centered_tolerance": 0.15,

    # Book: a belt hold closes "near the high" (bullish) or "near the low"
    # (bearish), leaving only a small wick at that end. We allow a wick of up
    # to 20% of the range there.
    "belt_hold_close_ratio": 0.20,

    # Book: a belt hold opens exactly on its low (bullish) or high (bearish).
    # Daily index data almost never prints the open exactly on the extreme,
    # so we allow the open within 2% of the range of it. This is our
    # adaptation, not the book's wording.
    "belt_hold_open_tolerance_ratio": 0.02,

    # Index points treated as equal for "open equals the low/high".
    # Data-resolution detail, not a rule from the book.
    "tolerance": 0.05,
}


def detect_context_patterns(df, config=None):
    """
    Add Chapter 6 shape columns to a daily OHLCV DataFrame.

    Geometry only: nothing here knows about trend. See
    market_context/pattern_context.py for the setups that combine these shapes
    with the prevailing market environment.
    """

    cfg = dict(DEFAULT_CONFIG)
    if config:
        cfg.update(config)

    tol = cfg["tolerance"]

    df = add_candle_metrics(df)

    has_range = df["Range"] > 0
    safe_range = df["Range"].where(has_range)

    body_ratio = df["Body"] / safe_range
    upper_ratio = df["Upper_Wick"] / safe_range
    lower_ratio = df["Lower_Wick"] / safe_range

    # Where the middle of the real body sits inside the day's range:
    # 0.0 = at the low, 0.5 = centred, 1.0 = at the high.
    body_mid = (
        df[["Open", "Close"]].max(axis=1)
        + df[["Open", "Close"]].min(axis=1)
    ) / 2
    body_center = (body_mid - df["Low"]) / safe_range

    df["Body_Ratio"] = body_ratio
    df["Upper_Shadow_Ratio"] = upper_ratio
    df["Lower_Shadow_Ratio"] = lower_ratio
    df["Body_Center"] = body_center
    df["Doji_Body"] = has_range & (body_ratio <= cfg["doji_body_ratio"])
    df["Centered_Body"] = (
        has_range
        & ((body_center - 0.5).abs() <= cfg["centered_tolerance"])
    )

    # --- Regular doji -----------------------------------------------------
    # Book: while a doji is indecision, where the open and close sit in the
    # day's range still tells you who won the day. Open and close in the top
    # half favours the bulls, the bottom half favours the bears.
    df["Regular_Doji"] = df["Doji_Body"]

    df["Doji_Bias"] = ""
    df.loc[df["Doji_Body"] & (body_center > 0.5), "Doji_Bias"] = "Bullish"
    df.loc[df["Doji_Body"] & (body_center < 0.5), "Doji_Bias"] = "Bearish"
    df.loc[df["Doji_Body"] & (body_center == 0.5), "Doji_Bias"] = "Neutral"

    # --- Long legged doji -------------------------------------------------
    # Book: small stick with very long wicks (legs) on each end, the small
    # candle normally close to the centre of the candlestick.
    df["Long_Legged_Doji"] = (
        df["Doji_Body"]
        & (lower_ratio >= cfg["long_legged_wick_ratio"])
        & (upper_ratio >= cfg["long_legged_wick_ratio"])
        & df["Centered_Body"]
    )

    # --- Spinning top -----------------------------------------------------
    # Book: small body, wicks sticking out on both ends, body close to the
    # centre, and both wicks at least as wide as the body. A body small enough
    # to be a doji is left to the doji patterns above so the two do not
    # overlap.
    df["Spinning_Top"] = (
        has_range
        & (body_ratio > cfg["doji_body_ratio"])
        & (body_ratio <= cfg["small_body_ratio"])
        & (df["Upper_Wick"] >= df["Body"])
        & (df["Lower_Wick"] >= df["Body"])
        & df["Centered_Body"]
    )

    # --- Belt holds -------------------------------------------------------
    # Book: a belt hold is a marubozu with no wick on the opening end, so the
    # open equals the low (bullish) or the high (bearish), and the close ends
    # near the opposite extreme leaving only a small wick there.
    open_band = (df["Range"] * cfg["belt_hold_open_tolerance_ratio"]).clip(
        lower=tol
    )

    opens_on_low = (df["Open"] - df["Low"]).abs() <= open_band
    opens_on_high = (df["High"] - df["Open"]).abs() <= open_band

    df["Bullish_Belt_Hold"] = (
        (df["Close"] > df["Open"])
        & opens_on_low
        & (upper_ratio <= cfg["belt_hold_close_ratio"])
    )

    df["Bearish_Belt_Hold"] = (
        (df["Close"] < df["Open"])
        & opens_on_high
        & (lower_ratio <= cfg["belt_hold_close_ratio"])
    )

    pattern_columns = [
        "Regular_Doji",
        "Long_Legged_Doji",
        "Spinning_Top",
        "Bullish_Belt_Hold",
        "Bearish_Belt_Hold",
    ]

    df["Context_Patterns"] = df[pattern_columns].apply(
        lambda row: "|".join(name for name in pattern_columns if row[name]),
        axis=1,
    )

    return df


def scan_context_patterns(df, config=None):
    """
    Return every detected Chapter 6 shape as one row, with the invalidation
    level the book attaches to it (signal low for bullish, high for bearish).
    """

    df = detect_context_patterns(df, config=config)

    pattern_columns = [
        "Regular_Doji",
        "Long_Legged_Doji",
        "Spinning_Top",
        "Bullish_Belt_Hold",
        "Bearish_Belt_Hold",
    ]

    # A regular doji takes its bias from where the open and close sit in the
    # day's range. The long legged doji and the spinning top take their
    # direction from the trend they interrupt, so geometry alone cannot say.
    bull_bear = {
        "Regular_Doji": None,
        "Long_Legged_Doji": "Undecided",
        "Spinning_Top": "Undecided",
        "Bullish_Belt_Hold": "Bullish",
        "Bearish_Belt_Hold": "Bearish",
    }

    rows = []

    for pattern in pattern_columns:

        hits = df[df[pattern]]

        for date, candle in hits.iterrows():

            direction = bull_bear[pattern]
            if direction is None:
                direction = candle["Doji_Bias"] or "Undecided"

            if direction == "Bullish":
                invalidation = candle["Low"]
            elif direction == "Bearish":
                invalidation = candle["High"]
            else:
                invalidation = None

            rows.append(
                {
                    "Date": date,
                    "Pattern": pattern,
                    "Direction": direction,
                    "Open": candle["Open"],
                    "High": candle["High"],
                    "Low": candle["Low"],
                    "Close": candle["Close"],
                    "Body_Ratio": candle["Body_Ratio"],
                    "Body_Center": candle["Body_Center"],
                    "Upper_Shadow_Ratio": candle["Upper_Shadow_Ratio"],
                    "Lower_Shadow_Ratio": candle["Lower_Shadow_Ratio"],
                    "Invalidation_Level": invalidation,
                }
            )

    columns = [
        "Date",
        "Pattern",
        "Direction",
        "Open",
        "High",
        "Low",
        "Close",
        "Body_Ratio",
        "Body_Center",
        "Upper_Shadow_Ratio",
        "Lower_Shadow_Ratio",
        "Invalidation_Level",
    ]

    if not rows:
        return pd.DataFrame(columns=columns)

    result = pd.DataFrame(rows, columns=columns)
    return result.sort_values(["Date", "Pattern"]).reset_index(drop=True)
