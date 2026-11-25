
from patterns.candle_utils import add_long_lower_shadow_shape
from market_context.trend_detector import detect_market_trend


def detect_hanging_man(df):

    df = add_long_lower_shadow_shape(df)

    df["Hanging_Man_Shape"] = df["Long_Lower_Shadow_Shape"]

    # Get common market trend
    df = detect_market_trend(df)

    # Use previous session's trend
    df["Prior_Market_Trend"] = df["Market_Trend"].shift(1)

    # Hanging Man requires a preceding bullish trend
    df["Hanging_Man_Setup"] = (
        df["Hanging_Man_Shape"] &
        (df["Prior_Market_Trend"] == "Bullish")
    )

    return df
