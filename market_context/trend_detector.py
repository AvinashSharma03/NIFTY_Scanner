"""
Multi-timeframe trend classification.

The original implementation hard-coded four lookbacks. They are now defaults so
the context sweep can vary the session counts without changing the labels the
rest of the project keys on ("2W", "1M", "3M", "6M").
"""

import pandas as pd

from indicators.moving_averages import add_moving_averages


DEFAULT_PERIODS = {
    "2W": 10,
    "1M": 20,
    "3M": 60,
    "6M": 120,
}


def detect_market_trend(df, periods=None):
    """Classify the trend over each lookback using price change and SMMA slope."""

    periods = dict(DEFAULT_PERIODS if periods is None else periods)

    df = add_moving_averages(df)

    for label, period in periods.items():

        # Price change over the selected period
        df[f"Price_Change_{label}"] = (
            df["Close"].pct_change(period) * 100
        )

        # SMMA 20 direction over the selected period
        df[f"SMMA20_Slope_{label}"] = (
            df["SMMA_20"] - df["SMMA_20"].shift(period)
        )

        # Trend classification
        df[f"Trend_{label}"] = "Sideways"

        bullish = (
            (df[f"Price_Change_{label}"] > 0) &
            (df[f"SMMA20_Slope_{label}"] > 0)
        )

        bearish = (
            (df[f"Price_Change_{label}"] < 0) &
            (df[f"SMMA20_Slope_{label}"] < 0)
        )

        df.loc[bullish, f"Trend_{label}"] = "Bullish"
        df.loc[bearish, f"Trend_{label}"] = "Bearish"

    return df
