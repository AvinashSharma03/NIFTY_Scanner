"""
Chapter 5 single-stick patterns.

Source: Russell Rhoads, Candlestick Charting Explained (2008), Chapter 5.

This module is deliberately geometry only. It answers "does this candle look
like the pattern?" It says nothing about trend, confirmation or trade quality.
Those belong in market_context/ and evaluation/.

Every numeric threshold below that the book does not state explicitly is an
implementation choice, kept configurable through the `config` argument.
"""

import pandas as pd

from patterns.candle_utils import add_candle_metrics


# Thresholds are our own implementation choices unless a comment says "book".
DEFAULT_CONFIG = {
    # Book: a long white / long black candle has a real body of at least 90%
    # of the total high-low range.
    "long_body_ratio": 0.90,

    # A Marubozu is a long candle with no shadow at one or both ends, so it
    # also has to be a long body. We reuse the book's 90% rule rather than
    # inventing a second threshold.
    "marubozu_body_ratio": 0.90,

    # Book: open and close are "equal or very close" for a doji, but gives no
    # number. We treat a body of up to 10% of the range as close enough.
    "doji_body_ratio": 0.10,

    # Book: Dragonfly and Gravestone Doji have a "long" shadow, but gives no
    # minimum. We require at least 60% of the range.
    "long_shadow_ratio": 0.60,

    # The shadow at the opposite end must be small for a Doji variant. We
    # allow up to 10% of the range.
    #
    # This is also how the book's "open = high = close" near-equality is
    # measured. Comparing in index points does not work: with a real daily
    # range the three prices are never equal to the last decimal, so every
    # Doji variant would be missed.
    "short_shadow_ratio": 0.10,

    # Index points treated as "equal" by the near-equality comparisons below.
    # This is a data-resolution detail (NIFTY prices carry decimals), not a
    # rule from the book.
    "tolerance": 0.05,
}


def detect_book_patterns(df, config=None):
    """
    Add Chapter 5 pattern columns to a daily OHLCV DataFrame.

    Returns a copy of `df` with candle metrics, per-pattern boolean columns
    and one combined `Book_Patterns` column listing every pattern that fired
    on that candle.
    """

    cfg = dict(DEFAULT_CONFIG)
    if config:
        cfg.update(config)

    tol = cfg["tolerance"]

    df = add_candle_metrics(df)

    has_range = df["Range"] > 0

    # Ratios as fractions of the total range (NaN where the range is zero,
    # e.g. a limit-locked session with Open == High == Low == Close).
    safe_range = df["Range"].where(has_range)
    df["Body_Ratio"] = df["Body"] / safe_range
    df["Upper_Shadow_Ratio"] = df["Upper_Wick"] / safe_range
    df["Lower_Shadow_Ratio"] = df["Lower_Wick"] / safe_range

    is_bullish = df["Close"] > df["Open"]
    is_bearish = df["Close"] < df["Open"]

    near = lambda a, b: (a - b).abs() <= tol  # noqa: E731

    long_body = has_range & (df["Body_Ratio"] >= cfg["long_body_ratio"])
    small_body = has_range & (df["Body_Ratio"] <= cfg["doji_body_ratio"])
    long_lower = df["Lower_Shadow_Ratio"] >= cfg["long_shadow_ratio"]
    long_upper = df["Upper_Shadow_Ratio"] >= cfg["long_shadow_ratio"]
    short_lower = df["Lower_Shadow_Ratio"] <= cfg["short_shadow_ratio"]
    short_upper = df["Upper_Shadow_Ratio"] <= cfg["short_shadow_ratio"]

    # --- Long White Candle (book: bullish, body >= 90% of range) -----------
    df["Long_White_Candle"] = is_bullish & long_body

    # --- White Marubozu variations ----------------------------------------
    marubozu_body = (
        has_range & (df["Body_Ratio"] >= cfg["marubozu_body_ratio"])
    )

    # Full: no shadows at either end.
    df["White_Marubozu_Full"] = (
        is_bullish & near(df["Open"], df["Low"]) & near(df["Close"], df["High"])
    )

    # Closing: closes at the high, shadow remaining below the open.
    df["White_Marubozu_Closing"] = (
        is_bullish
        & marubozu_body
        & near(df["Close"], df["High"])
        & ~near(df["Open"], df["Low"])
    )

    # Opening: opens at the low, shadow remaining above the close.
    df["White_Marubozu_Opening"] = (
        is_bullish
        & marubozu_body
        & near(df["Open"], df["Low"])
        & ~near(df["Close"], df["High"])
    )

    df["White_Marubozu"] = (
        df["White_Marubozu_Full"]
        | df["White_Marubozu_Closing"]
        | df["White_Marubozu_Opening"]
    )

    # --- Dragonfly Doji ---------------------------------------------------
    # Open == High == Close, long lower shadow, low acts as support.
    # The "open = high = close" part is the small body plus the small upper
    # shadow; see short_shadow_ratio above.
    df["Dragonfly_Doji"] = (
        small_body
        & long_lower
        & short_upper
    )

    # --- Long Black Candle (book: bearish, body >= 90% of range) ----------
    df["Long_Black_Candle"] = is_bearish & long_body

    # --- Black Marubozu variations ----------------------------------------
    df["Black_Marubozu_Full"] = (
        is_bearish & near(df["Open"], df["High"]) & near(df["Close"], df["Low"])
    )

    df["Black_Marubozu_Closing"] = (
        is_bearish
        & marubozu_body
        & near(df["Close"], df["Low"])
        & ~near(df["Open"], df["High"])
    )

    df["Black_Marubozu_Opening"] = (
        is_bearish
        & marubozu_body
        & near(df["Open"], df["High"])
        & ~near(df["Close"], df["Low"])
    )

    df["Black_Marubozu"] = (
        df["Black_Marubozu_Full"]
        | df["Black_Marubozu_Closing"]
        | df["Black_Marubozu_Opening"]
    )

    # --- Gravestone Doji --------------------------------------------------
    # Open == Close == Low, long upper shadow, high acts as resistance.
    df["Gravestone_Doji"] = (
        small_body
        & long_upper
        & short_lower
    )

    # Patterns that appear more than once in a name are only listed once.
    pattern_columns = [
        "Long_White_Candle",
        "White_Marubozu",
        "Dragonfly_Doji",
        "Long_Black_Candle",
        "Black_Marubozu",
        "Gravestone_Doji",
    ]

    df["Book_Patterns"] = df[pattern_columns].apply(
        lambda row: "|".join(name for name in pattern_columns if row[name]),
        axis=1,
    )

    return df


def scan_book_patterns(df, config=None):
    """
    Return every detected Chapter 5 pattern as one row.

    Columns: pattern name, direction, OHLC, body/range metrics and the
    invalidation level the book attaches to that pattern's extreme.
    """

    df = detect_book_patterns(df, config=config)

    pattern_columns = [
        "Long_White_Candle",
        "White_Marubozu",
        "Dragonfly_Doji",
        "Long_Black_Candle",
        "Black_Marubozu",
        "Gravestone_Doji",
    ]

    rows = []

    for pattern in pattern_columns:

        hits = df[df[pattern]]

        for date, candle in hits.iterrows():

            bullish = pattern in {
                "Long_White_Candle",
                "White_Marubozu",
                "Dragonfly_Doji",
            }

            rows.append(
                {
                    "Date": date,
                    "Pattern": pattern,
                    "Direction": "Bullish" if bullish else "Bearish",
                    "Open": candle["Open"],
                    "High": candle["High"],
                    "Low": candle["Low"],
                    "Close": candle["Close"],
                    "Body_Ratio": candle["Body_Ratio"],
                    "Upper_Shadow_Ratio": candle["Upper_Shadow_Ratio"],
                    "Lower_Shadow_Ratio": candle["Lower_Shadow_Ratio"],
                    # Book: the signal candle's low supports a bullish signal and
                    # its high resists a bearish signal. A break through that
                    # level invalidates the signal.
                    "Invalidation_Level": (
                        candle["Low"] if bullish else candle["High"]
                    ),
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
        "Upper_Shadow_Ratio",
        "Lower_Shadow_Ratio",
        "Invalidation_Level",
    ]

    if not rows:
        return pd.DataFrame(columns=columns)

    result = pd.DataFrame(rows, columns=columns)
    result = result.sort_values(["Date", "Pattern"]).reset_index(drop=True)

    return result
