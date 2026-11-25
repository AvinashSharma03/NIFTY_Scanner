
import pandas as pd
import mplfinance as mpf

from indicators.moving_averages import add_moving_averages

nifty = pd.read_csv(
    "nifty_data.csv",
    index_col="Date",
    parse_dates=True
)

results = add_moving_averages(nifty)

chart_data = results.tail(100)

ap = [
    mpf.make_addplot(chart_data["SMA_20"], color="blue"),
    mpf.make_addplot(chart_data["SMA_50"], color="navy"),
    mpf.make_addplot(chart_data["EMA_20"], color="orange"),
    mpf.make_addplot(chart_data["EMA_50"], color="red"),
    mpf.make_addplot(chart_data["SMMA_20"], color="green"),
    mpf.make_addplot(chart_data["SMMA_50"], color="purple")
]

mpf.plot(
    chart_data,
    type="candle",
    style="yahoo",
    volume=True,
    addplot=ap,
    title="NIFTY 50 - Moving Average Comparison",
    ylabel="Price",
    figsize=(16, 9),
    tight_layout=True
)
