
import pandas as pd
import matplotlib.pyplot as plt

from market_context.trend_detector import detect_market_trend
from market_context.trend_scoring import calculate_trend_score


# Load NIFTY data
nifty = pd.read_csv(
    "nifty_data.csv",
    index_col="Date",
    parse_dates=True
)


# Calculate trends
results = detect_market_trend(nifty)

for period in ["2W", "1M", "3M", "6M"]:
    results[f"Prior_Trend_{period}"] = (
        results[f"Trend_{period}"].shift(1)
    )

results = calculate_trend_score(results)


# Remove rows without complete trend history
results = results.dropna(
    subset=[
        "Prior_Trend_2W",
        "Prior_Trend_1M",
        "Prior_Trend_3M",
        "Prior_Trend_6M"
    ]
)


# Current market information
latest = results.iloc[-1]

print("\n========== NIFTY TREND DASHBOARD ==========\n")

print("Latest Date:", results.index[-1].date())
print("NIFTY Close:", round(latest["Close"], 2))
print("Trend Score:", latest["Trend_Score"])
print("Market Context:", latest["Trend_Context"])

print("\nTimeframe Analysis:")

for period in ["2W", "1M", "3M", "6M"]:
    print(
        period,
        ":", latest[f"Prior_Trend_{period}"]
    )


# Trend distribution
distribution = results["Trend_Context"].value_counts()

print("\nTrend Distribution:")
print(distribution)


# Plot dashboard
fig, axes = plt.subplots(
    3, 1,
    figsize=(16, 13),
    gridspec_kw={"height_ratios": [2, 1, 1]}
)


# Chart 1: NIFTY price and moving averages
axes[0].plot(
    results.index,
    results["Close"],
    label="NIFTY Close"
)

axes[0].plot(
    results.index,
    results["SMMA_20"],
    label="SMMA 20"
)

axes[0].plot(
    results.index,
    results["SMMA_50"],
    label="SMMA 50"
)

axes[0].set_title("NIFTY 50 - Price and Moving Averages")
axes[0].set_ylabel("Index Value")
axes[0].legend()
axes[0].grid(True)


# Chart 2: Trend score
axes[1].plot(
    results.index,
    results["Trend_Score"],
    label="Trend Score"
)

axes[1].axhline(50, linestyle="--")
axes[1].axhline(-50, linestyle="--")
axes[1].axhline(0, linestyle="-")

axes[1].set_title("Multi-Timeframe Trend Score")
axes[1].set_ylabel("Score")
axes[1].legend()
axes[1].grid(True)


# Chart 3: Trend distribution
distribution = (
    results["Trend_Context"]
    .value_counts()
    .reindex(["Bullish", "Neutral", "Bearish"], fill_value=0)
)

axes[2].bar(
    distribution.index,
    distribution.values
)

axes[2].set_title("Market Trend Distribution")
axes[2].set_ylabel("Number of Sessions")
axes[2].grid(axis="y")


plt.tight_layout()

plt.savefig(
    "trend_dashboard.png",
    dpi=150
)

plt.show()
