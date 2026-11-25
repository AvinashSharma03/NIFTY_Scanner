"""
Momentum and volatility indicators from Chapter 11.

Rhoads gives the parameters explicitly:

    RSI             14 periods, 30 oversold, 70 overbought (Wilder, 1978)
    Stochastics     14 periods, %D is a 3-period average of %K
    Bollinger       20-period simple moving average, bands a number of
                    standard deviations away (2 is the conventional choice)

The stochastic overbought/oversold levels are a book inconsistency. Chapter 11
says 30/70, while Chapter 13 says it uses "the standard levels of 20 for
oversold and 80 for overbought" and notes they differ from the RSI levels. The
stochastic chart in Chapter 11 is drawn with 20/80, so that is the default
here, and it is configurable.
"""

import numpy as np
import pandas as pd


DEFAULT_CONFIG = {
    "rsi_period": 14,
    "rsi_oversold": 30,
    "rsi_overbought": 70,
    "stoch_period": 14,
    "stoch_smoothing": 3,
    "stoch_oversold": 20,
    "stoch_overbought": 80,
    "bollinger_period": 20,
    "bollinger_std": 2.0,
}


def calculate_rsi(close, period=14):
    """Wilder's RSI: smoothed average gain against smoothed average loss."""

    delta = close.diff()

    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    average_gain = gain.ewm(
        alpha=1 / period, adjust=False, min_periods=period
    ).mean()

    average_loss = loss.ewm(
        alpha=1 / period, adjust=False, min_periods=period
    ).mean()

    relative_strength = average_gain / average_loss.replace(0, np.nan)

    rsi = 100 - (100 / (1 + relative_strength))

    # A period with no losses is fully overbought; no movement at all is
    # neutral rather than undefined.
    rsi = rsi.where(average_loss != 0, 100.0)
    rsi = rsi.where(~((average_loss == 0) & (average_gain == 0)), 50.0)

    return rsi


def calculate_stochastic(df, period=14, smoothing=3):
    """
    Fast %K and slow %D.

    Book: %K = 100 x (close - lowest low) / (highest high - lowest low)
    and %D is a 3-period moving average of %K.
    """

    lowest_low = df["Low"].rolling(window=period).min()
    highest_high = df["High"].rolling(window=period).max()

    span = (highest_high - lowest_low).replace(0, np.nan)

    percent_k = 100 * (df["Close"] - lowest_low) / span
    percent_d = percent_k.rolling(window=smoothing).mean()

    return percent_k, percent_d


def add_oscillators(df, config=None):
    """
    Add the RSI, stochastic and Bollinger columns, plus a state label for each.
    """

    cfg = dict(DEFAULT_CONFIG)
    if config:
        cfg.update(config)

    df = df.copy()

    close = df["Close"]

    df[f"RSI_{cfg['rsi_period']}"] = calculate_rsi(
        close, cfg["rsi_period"]
    )

    percent_k, percent_d = calculate_stochastic(
        df, cfg["stoch_period"], cfg["stoch_smoothing"]
    )

    df["Stoch_K"] = percent_k
    df["Stoch_D"] = percent_d

    middle = close.rolling(window=cfg["bollinger_period"]).mean()
    deviation = close.rolling(window=cfg["bollinger_period"]).std(ddof=0)

    df["BB_Mid"] = middle
    df["BB_Upper"] = middle + cfg["bollinger_std"] * deviation
    df["BB_Lower"] = middle - cfg["bollinger_std"] * deviation

    rsi = df[f"RSI_{cfg['rsi_period']}"]

    df["RSI_State"] = "Neutral"
    df.loc[rsi <= cfg["rsi_oversold"], "RSI_State"] = "Oversold"
    df.loc[rsi >= cfg["rsi_overbought"], "RSI_State"] = "Overbought"

    df["Stoch_State"] = "Neutral"
    df.loc[percent_d <= cfg["stoch_oversold"], "Stoch_State"] = "Oversold"
    df.loc[percent_d >= cfg["stoch_overbought"], "Stoch_State"] = "Overbought"

    df["BB_Position"] = "Inside"
    df.loc[df["Close"] >= df["BB_Upper"], "BB_Position"] = "Above_Upper"
    df.loc[df["Close"] <= df["BB_Lower"], "BB_Position"] = "Below_Lower"

    return df
