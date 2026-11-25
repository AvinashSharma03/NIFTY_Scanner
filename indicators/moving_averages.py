
def calculate_smma(series, period):

    smma = series.copy() * 0.0
    smma[:] = float("nan")

    if len(series) < period:
        return smma

    # Initial SMMA value = SMA
    smma.iloc[period - 1] = series.iloc[:period].mean()

    # Subsequent SMMA values
    for i in range(period, len(series)):

        smma.iloc[i] = (
            smma.iloc[i - 1] * (period - 1)
            + series.iloc[i]
        ) / period

    return smma


def add_moving_averages(df):

    df = df.copy()

    close = df["Close"]

    # Simple Moving Average
    df["SMA_10"] = close.rolling(window=10).mean()
    df["SMA_20"] = close.rolling(window=20).mean()
    df["SMA_50"] = close.rolling(window=50).mean()

    # Exponential Moving Average
    df["EMA_20"] = close.ewm(
        span=20, adjust=False
    ).mean()

    df["EMA_50"] = close.ewm(
        span=50, adjust=False
    ).mean()

    # Smoothed Moving Average
    df["SMMA_20"] = calculate_smma(close, 20)
    df["SMMA_50"] = calculate_smma(close, 50)

    return df
