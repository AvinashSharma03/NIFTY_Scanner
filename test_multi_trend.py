
import pandas as pd

from market_context.trend_detector import detect_market_trend

nifty = pd.read_csv(
    "nifty_data.csv",
    index_col="Date",
    parse_dates=True
)

results = detect_market_trend(nifty)

columns = [
    "Close",
    "Trend_2W",
    "Trend_1M",
    "Trend_3M",
    "Trend_6M"
]

print("\nMulti-Timeframe Market Trend:\n")

print(results[columns].tail(30).to_string())

print("\nLatest Market Trend:")

print(results[columns].iloc[-1])
