"""
Pattern confirmation and invalidation.

Rhoads treats confirmation as part of the hammer and the hanging man: the
pattern is not tradable until the next day's opening price agrees with it.

    Hammer       confirmed when the next open is ABOVE the hammer's close.
    Hanging man  confirmed when the next open is BELOW the hanging man's close.

The book also names the failure level for these, and for the Chapter 6 shapes
generally: the signal candle's extreme. A hammer or bullish signal dies when
its low is broken; a hanging man or bearish signal dies when its high is
broken.

All lookups use shift(-1) on the following session only, so nothing here
reads data that would not be available when the confirmation is acted on.
"""


REQUIRED_SETUP_COLUMNS = ("Hammer_Setup", "Hanging_Man_Setup")


def _require_setup_columns(df):
    missing = [c for c in REQUIRED_SETUP_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(
            "Confirmation needs setup columns from "
            "market_context.pattern_context.add_pattern_setups; missing: "
            + ", ".join(missing)
        )


def add_hammer_hanging_man_confirmation(df):
    """
    Add next-session open confirmation and the book's failure levels.
    """

    _require_setup_columns(df)

    df = df.copy()

    next_open = df["Open"].shift(-1)
    next_low = df["Low"].shift(-1)
    next_high = df["High"].shift(-1)

    df["Next_Open"] = next_open

    # Book: confirmation is the next day's opening price agreeing with the
    # signal, not the next close.
    df["Hammer_Confirmed"] = df["Hammer_Setup"] & (next_open > df["Close"])
    df["Hanging_Man_Confirmed"] = df["Hanging_Man_Setup"] & (
        next_open < df["Close"]
    )

    # Book: the low of the hammer is the support level that invalidates the
    # signal, and the high of the hanging man is the resistance level.
    df["Hammer_Low_Broken"] = df["Hammer_Setup"] & (next_low < df["Low"])
    df["Hanging_Man_High_Broken"] = df["Hanging_Man_Setup"] & (
        next_high > df["High"]
    )

    return df


def add_neck_line_confirmation(df):
    """
    Add confirmation for the Chapter 7-8 neck lines.

    The book calls the neck line "a trend confirmer and more of a
    classification than a distinct pattern", and its in/on neck variants are
    hard to tell apart. It gives no next-day rule, so this is our choice:
    the trend has only continued if the following session closes beyond the
    signal candle's extreme. Until then the neck line is a setup, not a trade.
    """

    required = ("Bullish_Neck_Line_Setup", "Bearish_Neck_Line_Setup")

    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(
            "Neck line confirmation needs setups from "
            "market_context.pattern_context.add_double_setups; missing: "
            + ", ".join(missing)
        )

    df = df.copy()

    next_close = df["Close"].shift(-1)

    df["Bullish_Neck_Line_Confirmed"] = df["Bullish_Neck_Line_Setup"] & (
        next_close > df["High"]
    )
    df["Bearish_Neck_Line_Confirmed"] = df["Bearish_Neck_Line_Setup"] & (
        next_close < df["Low"]
    )

    return df


def add_inverted_hammer_confirmation(df):
    """
    Add next-session confirmation for the inverted hammers (Chapters 7-8).

    Book, bullish inverted hammer: only valid when the open of the following
    day is higher than the low of the inverted hammer day.

    The bearish confirmation is the same rule mirrored, which the book implies
    when it names the open and high of the hammer day as its failure levels.
    """

    required = (
        "Bullish_Inverted_Hammer_Setup",
        "Bearish_Inverted_Hammer_Setup",
    )

    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(
            "Inverted hammer confirmation needs setups from "
            "market_context.pattern_context.add_double_setups; missing: "
            + ", ".join(missing)
        )

    df = df.copy()

    next_open = df["Open"].shift(-1)
    df["Next_Open"] = next_open

    df["Bullish_Inverted_Hammer_Confirmed"] = df[
        "Bullish_Inverted_Hammer_Setup"
    ] & (next_open > df["Low"])

    df["Bearish_Inverted_Hammer_Confirmed"] = df[
        "Bearish_Inverted_Hammer_Setup"
    ] & (next_open < df["High"])

    return df
