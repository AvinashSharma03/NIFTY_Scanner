
import pandas as pd

from market_context.trend_detector import detect_market_trend

nifty = pd.read_csv(
    "nifty_data.csv",
    index_col="Date",
    parse_dates=True
)

results = detect_market_trend(nifty)

print("\nLatest NIFTY Market Trend:\n")

print(
    results[
        [
            "Close",
            "SMMA_20",
            "SMMA_50",
            "SMMA20_Slope_2W",
            "Price_Change_2W",
            "Trend_2W"
        ]
    ].tail(15).round(2).to_string()
)

print("\nCurrent Trend:", results["Trend_2W"].iloc[-1])
