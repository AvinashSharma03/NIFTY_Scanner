"""
Market environment and pattern setups.

The Chapter 6 patterns are only signals in the right environment: Rhoads is
explicit that a hammer after a downtrend and a hanging man after an uptrend
are the same candle with opposite meanings, that belt holds invert only in a
trend, and that a long legged doji seen in a range-bound market should be
ignored ("do nothing").

This module attaches the environment, using the project's existing multi
timeframe trend detector and scoring, always with a one-session shift so no
decision uses information from the session it is testing.
"""

from patterns.book_context_patterns import detect_context_patterns
from patterns.book_double_patterns import (
    ALL_DOUBLE_PATTERNS,
    REQUIRED_ENVIRONMENT,
    detect_double_patterns,
)
from patterns.book_triple_patterns import (
    ALL_TRIPLE_PATTERNS,
    REQUIRED_ENVIRONMENT as TRIPLE_REQUIRED_ENVIRONMENT,
    detect_triple_patterns,
)
from patterns.candle_utils import add_long_lower_shadow_shape

from market_context.trend_detector import detect_market_trend
from market_context.trend_scoring import calculate_trend_score


PERIODS = ("2W", "1M", "3M", "6M")


def _context_options(context_config):
    """Normalise the optional context overrides used by the lookback sweep."""

    options = dict(context_config or {})

    return {
        "periods": options.get("periods"),
        "weights": options.get("weights"),
        "threshold": options.get("threshold", 50),
    }


def add_prior_trend(df, periods=None, weights=None, threshold=50):
    """
    Add the trend context as known *before* each session.

    Every timeframe trend is shifted by one session, so a pattern detected on
    session t is judged only on sessions up to t-1. `periods` is a mapping of
    label to session count; the labels stay the same so every downstream
    column and weight keeps working when the lookback is swept.
    """

    df = detect_market_trend(df, periods=periods)

    labels = periods if periods is not None else PERIODS

    for period in labels:
        df[f"Prior_Trend_{period}"] = df[f"Trend_{period}"].shift(1)

    return calculate_trend_score(df, weights=weights, threshold=threshold)


def add_market_environment(df, periods=None, weights=None, threshold=50):
    """
    Classify the market environment the book uses: Bullish, Bearish or
    Range bound. Trend_Context's Neutral becomes Range_Bound.
    """

    df = add_prior_trend(df, periods, weights, threshold)

    df["Market_Environment"] = df["Trend_Context"].replace(
        {"Neutral": "Range_Bound"}
    )

    return df


def add_pattern_setups(df, config=None, context_config=None):
    """
    Attach Chapter 6 shapes to the environment they occur in.

    A *_Setup column is True only when the geometry appears in the environment
    the book asks for. Shapes outside that environment are left in the frame
    as geometry but are not setups.
    """

    df = detect_context_patterns(df, config=config)
    df = add_long_lower_shadow_shape(df)
    df = add_market_environment(df, **_context_options(context_config))

    environment = df["Market_Environment"]

    # Hammer: same shape as the hanging man, but after a downtrend.
    df["Hammer_Setup"] = (
        df["Long_Lower_Shadow_Shape"] & (environment == "Bearish")
    )

    # Hanging man: the same shape at the top of an uptrend.
    df["Hanging_Man_Setup"] = (
        df["Long_Lower_Shadow_Shape"] & (environment == "Bullish")
    )

    # Belt holds reverse the trend they appear in.
    df["Bullish_Belt_Hold_Setup"] = (
        df["Bullish_Belt_Hold"] & (environment == "Bearish")
    )

    df["Bearish_Belt_Hold_Setup"] = (
        df["Bearish_Belt_Hold"] & (environment == "Bullish")
    )

    # Long legged doji and spinning top are reversal signals only inside a
    # trend. In a range-bound market the book says to do nothing.
    in_trend = environment.isin(["Bullish", "Bearish"])
    df["Long_Legged_Doji_Setup"] = df["Long_Legged_Doji"] & in_trend
    df["Spinning_Top_Setup"] = df["Spinning_Top"] & in_trend

    # A reversal pattern opposes the trend it appears in.
    reversal_direction = environment.map(
        {"Bearish": "Bullish", "Bullish": "Bearish"}
    ).fillna("")

    for pattern in [
        "Long_Legged_Doji_Setup",
        "Spinning_Top_Setup",
    ]:
        df[f"{pattern}_Direction"] = ""
        df.loc[df[pattern], f"{pattern}_Direction"] = reversal_direction[
            df[pattern]
        ]

    df["Hammer_Setup_Direction"] = ""
    df.loc[df["Hammer_Setup"], "Hammer_Setup_Direction"] = "Bullish"

    df["Hanging_Man_Setup_Direction"] = ""
    df.loc[df["Hanging_Man_Setup"], "Hanging_Man_Setup_Direction"] = "Bearish"

    df["Bullish_Belt_Hold_Setup_Direction"] = ""
    df.loc[df["Bullish_Belt_Hold_Setup"], "Bullish_Belt_Hold_Setup_Direction"] = (
        "Bullish"
    )

    df["Bearish_Belt_Hold_Setup_Direction"] = ""
    df.loc[
        df["Bearish_Belt_Hold_Setup"], "Bearish_Belt_Hold_Setup_Direction"
    ] = "Bearish"

    return df


def add_double_setups(df, config=None, context_config=None):
    """
    Gate Chapters 7 and 8 patterns on the trend the book requires.

    Reversal patterns are only valid with a trend to reverse, and
    continuation patterns only confirm the trend they appear in. A two-stick
    shape outside its environment is geometry, not a setup.
    """

    df = detect_double_patterns(df, config=config)
    df = add_market_environment(df, **_context_options(context_config))

    environment = df["Market_Environment"]

    for pattern in ALL_DOUBLE_PATTERNS:
        df[f"{pattern}_Setup"] = (
            df[pattern] & (environment == REQUIRED_ENVIRONMENT[pattern])
        )

    return df


def add_triple_setups(df, config=None, context_config=None):
    """
    Gate Chapters 9 and 10 patterns on the trend the book requires.

    Same rule as the double-stick block: a reversal needs a trend to reverse,
    and a continuation needs the trend it confirms. A three-stick shape
    outside its environment is geometry, not a setup.
    """

    df = detect_triple_patterns(df, config=config)
    df = add_market_environment(df, **_context_options(context_config))

    environment = df["Market_Environment"]

    for pattern in ALL_TRIPLE_PATTERNS:
        df[f"{pattern}_Setup"] = (
            df[pattern] & (environment == TRIPLE_REQUIRED_ENVIRONMENT[pattern])
        )

    return df
