
import pandas as pd

from market_context.trend_detector import detect_market_trend
from market_context.trend_scoring import calculate_trend_score

# Load historical NIFTY data
nifty = pd.read_csv(
    "nifty_data.csv",
    index_col="Date",
    parse_dates=True
)

# Calculate multi-timeframe trends
results = detect_market_trend(nifty)

# Shift trends to use only previously available information
for period in ["2W", "1M", "3M", "6M"]:

    results[f"Prior_Trend_{period}"] = (
        results[f"Trend_{period}"].shift(1)
    )

# Calculate trend score
results = calculate_trend_score(results)

# Display latest 30 sessions
columns = [
    "Close",
    "Prior_Trend_2W",
    "Prior_Trend_1M",
    "Prior_Trend_3M",
    "Prior_Trend_6M",
    "Trend_Score",
    "Trend_Context"
]

print("\nLatest 30 Sessions:\n")
print(results[columns].tail(30).to_string())

# Overall distribution
print("\nTrend Context Distribution:\n")

print(
    results["Trend_Context"]
    .value_counts(dropna=False)
    .to_string()
)

print("\nTrend Context Percentages:\n")

print(
    (
        results["Trend_Context"]
        .value_counts(normalize=True, dropna=False) * 100
    ).round(2).to_string()
)
