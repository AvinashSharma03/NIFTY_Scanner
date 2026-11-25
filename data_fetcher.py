
import yfinance as yf
import pandas as pd

ticker = "^NSEI"

print("Fetching NIFTY 50 historical data...")

nifty = yf.download(
    ticker,
    period="1y",
    interval="1d",
    auto_adjust=False,
    progress=False
)

if nifty.empty:
    print("No data received.")
    exit()

# Flatten MultiIndex columns
if isinstance(nifty.columns, pd.MultiIndex):
    nifty.columns = nifty.columns.get_level_values(0)

# Keep only required columns
nifty = nifty[["Open", "High", "Low", "Close", "Volume"]]

# Remove missing values
nifty = nifty.dropna()

# Save clean data
nifty.to_csv("nifty_data.csv", index_label="Date")

print("\nLatest NIFTY 50 candles:")
print(nifty.tail(10))

print("\nTotal candles:", len(nifty))
print("\nClean data saved successfully!")

print("\nColumn names:", nifty.columns.tolist())
print("\nColumn type:", type(nifty.columns))