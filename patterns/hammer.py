
from patterns.candle_utils import add_long_lower_shadow_shape
from market_context.trend_detector import detect_market_trend
from market_context.trend_scoring import calculate_trend_score


def detect_hammer(df):

    df = add_long_lower_shadow_shape(df)

    df["Hammer_Shape"] = df["Long_Lower_Shadow_Shape"]

    # Calculate multi-timeframe trends
    df = detect_market_trend(df)

    # Use only information available before the Hammer candle
    for period in ["2W", "1M", "3M", "6M"]:

        df[f"Prior_Trend_{period}"] = (
            df[f"Trend_{period}"].shift(1)
        )

    # Calculate preceding trend context score
    df = calculate_trend_score(df)

    return df
