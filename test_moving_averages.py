
import pandas as pd

from indicators.moving_averages import add_moving_averages

nifty = pd.read_csv(
    "nifty_data.csv",
    index_col="Date",
    parse_dates=True
)

results = add_moving_averages(nifty)

print("\nLatest Moving Average Values:\n")

print(
    results[
        [
            "Close",
            "SMA_20",
            "EMA_20",
            "SMMA_20",
            "SMA_50",
            "EMA_50",
            "SMMA_50"
        ]
    ].tail(10).round(2).to_string()
)

print("\nMoving Average calculation completed!")
