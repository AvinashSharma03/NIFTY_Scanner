from patterns.candle_utils import add_long_lower_shadow_shape
from market_context.pattern_context import add_market_environment


def detect_hanging_man(df):
    """
    Hanging man: the hammer shape, but at the top of an uptrend.

    This used to read a single `Market_Trend` column that the multi-timeframe
    refactor removed, which made the detector raise KeyError. It now uses the
    same environment as the live pipeline (`add_market_environment`), which
    shifts every timeframe trend by one session so a setup is judged only on
    information available before its own candle.
    """

    df = add_long_lower_shadow_shape(df)

    df["Hanging_Man_Shape"] = df["Long_Lower_Shadow_Shape"]

    df = add_market_environment(df)

    df["Hanging_Man_Setup"] = (
        df["Hanging_Man_Shape"] &
        (df["Market_Environment"] == "Bullish")
    )

    return df
