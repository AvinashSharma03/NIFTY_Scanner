"""
Chapters 12-15: combining indicators with the pattern groups.

Chapter 12  RSI and stochastics with bullish reversal patterns (buy signals)
Chapter 13  RSI and stochastics with bearish reversal patterns (sell signals)
Chapter 14  moving averages and trendlines with bullish trending patterns
Chapter 15  moving averages with bearish trending patterns

The book's rules, kept as stated:

    RSI          oversold below 30, overbought above 70; look at the level
                 across the pattern's days, not a single day.
    Stochastics  fast %K crossing the slow %D while the reading is at an
                 extreme. 20/80 is the default (see indicators/oscillators.py
                 for the chapter's conflicting 30/70 wording).
    Bollinger    a pattern completing beyond a band is at an extreme.
    Moving avg   price above the 10-day average, or 10-day above 20-day, is
                 an uptrend; the mirrors are a downtrend.
    Trendlines   deliberately not automated. Chapter 11 concedes that drawing
                 them is subjective, and the project already defines the
                 market environment from multi-timeframe trend scores.

Nothing here changes detection. It only adds *confirmations* to existing
setups, so a candle shape never becomes a trade by itself.
"""

import pandas as pd

from indicators.moving_averages import add_moving_averages
from indicators.oscillators import DEFAULT_CONFIG as INDICATOR_CONFIG, add_oscillators
from market_context.pattern_context import (
    add_double_setups,
    add_pattern_setups,
    add_triple_setups,
)
from market_context.timeframe_context import add_timeframe_alignment
from patterns.book_double_patterns import (
    BEARISH_CONTINUATION as DOUBLE_BEARISH_CONTINUATION,
    BEARISH_REVERSAL as DOUBLE_BEARISH_REVERSAL,
    BULLISH_CONTINUATION as DOUBLE_BULLISH_CONTINUATION,
    BULLISH_REVERSAL as DOUBLE_BULLISH_REVERSAL,
)
from patterns.book_triple_patterns import (
    BEARISH_CONTINUATION as TRIPLE_BEARISH_CONTINUATION,
    BEARISH_REVERSAL as TRIPLE_BEARISH_REVERSAL,
    BULLISH_CONTINUATION as TRIPLE_BULLISH_CONTINUATION,
    BULLISH_REVERSAL as TRIPLE_BULLISH_REVERSAL,
)


DEFAULT_CONFIG = {
    **INDICATOR_CONFIG,
    # Chapter 11's moving average examples: 10-day against 20-day.
    "fast_sma": 10,
    "slow_sma": 20,
    # The book says to consider the indicator across the pattern's days.
    "pattern_window": 3,
    "cross_lookback": 3,
}


# Chapter 6's trend-dependent reversal shapes plus every reversal pattern from
# Chapters 7-10. The Chapter 6 doji and spinning top are context only, with no
# direction of their own, so they are not counted as reversal signals here.
BULLISH_REVERSAL_SETUPS = (
    ["Hammer_Setup", "Bullish_Belt_Hold_Setup"]
    + [f"{name}_Setup" for name in DOUBLE_BULLISH_REVERSAL]
    + [f"{name}_Setup" for name in TRIPLE_BULLISH_REVERSAL]
)

BEARISH_REVERSAL_SETUPS = (
    ["Hanging_Man_Setup", "Bearish_Belt_Hold_Setup"]
    + [f"{name}_Setup" for name in DOUBLE_BEARISH_REVERSAL]
    + [f"{name}_Setup" for name in TRIPLE_BEARISH_REVERSAL]
)

BULLISH_TRENDING_SETUPS = [
    f"{name}_Setup"
    for name in DOUBLE_BULLISH_CONTINUATION + TRIPLE_BULLISH_CONTINUATION
]

BEARISH_TRENDING_SETUPS = [
    f"{name}_Setup"
    for name in DOUBLE_BEARISH_CONTINUATION + TRIPLE_BEARISH_CONTINUATION
]


def add_all_setups(
    df, config=None, context_config=None, timeframes=None
):
    """
    Run all three pattern chapters so every setup column exists.

    Each module computes the trend environment itself; the last result is the
    same one-session-shifted environment, so the overwrite is harmless.
    ``context_config`` overrides the trend lookbacks/weights for the sweep, and
    ``timeframes`` selects which higher-timeframe biases are aligned.
    """

    df = add_pattern_setups(
        df, config=config, context_config=context_config
    )
    df = add_double_setups(
        df, config=config, context_config=context_config
    )
    df = add_triple_setups(
        df, config=config, context_config=context_config
    )
    df = add_timeframe_alignment(df, timeframes=timeframes)

    return df


def add_indicator_context(df, config=None):
    """
    Add the indicators and the state columns the confluence rules read.
    """

    cfg = dict(DEFAULT_CONFIG)
    if config:
        cfg.update(config)

    df = add_moving_averages(df)
    df = add_oscillators(df, config=cfg)

    fast = cfg["fast_sma"]
    slow = cfg["slow_sma"]

    fast_column = f"SMA_{fast}"
    slow_column = f"SMA_{slow}"

    new_columns = {}

    if fast_column not in df.columns:
        new_columns[fast_column] = df["Close"].rolling(window=fast).mean()

    if slow_column not in df.columns:
        new_columns[slow_column] = df["Close"].rolling(window=slow).mean()

    rsi_column = f"RSI_{cfg['rsi_period']}"
    window = cfg["pattern_window"]

    # The book: consider indicator levels over the pattern, not just the day
    # it completes. A three-session window covers the longest pattern.
    new_columns["RSI_Window_Min"] = (
        df[rsi_column].rolling(window, min_periods=1).min()
    )
    new_columns["RSI_Window_Max"] = (
        df[rsi_column].rolling(window, min_periods=1).max()
    )

    new_columns["Stoch_D_Window_Min"] = (
        df["Stoch_D"].rolling(window, min_periods=1).min()
    )
    new_columns["Stoch_D_Window_Max"] = (
        df["Stoch_D"].rolling(window, min_periods=1).max()
    )

    new_columns["Stoch_Bull_Cross"] = (
        (df["Stoch_K"] > df["Stoch_D"])
        & (df["Stoch_K"].shift(1) <= df["Stoch_D"].shift(1))
    )

    new_columns["Stoch_Bear_Cross"] = (
        (df["Stoch_K"] < df["Stoch_D"])
        & (df["Stoch_K"].shift(1) >= df["Stoch_D"].shift(1))
    )

    lookback = cfg["cross_lookback"]

    new_columns["Stoch_Bull_Cross_Seen"] = (
        new_columns["Stoch_Bull_Cross"]
        .rolling(lookback, min_periods=1)
        .max()
        .fillna(False)
        .astype(bool)
    )

    new_columns["Stoch_Bear_Cross_Seen"] = (
        new_columns["Stoch_Bear_Cross"]
        .rolling(lookback, min_periods=1)
        .max()
        .fillna(False)
        .astype(bool)
    )

    new_columns["MA_Trend_Bullish"] = df[fast_column] > df[slow_column]
    new_columns["Price_Above_Fast_MA"] = df["Close"] > df[fast_column]

    return pd.concat(
        [df, pd.DataFrame(new_columns, index=df.index)], axis=1
    )


def _require_setups(df, setups):
    missing = [name for name in setups if name not in df.columns]
    if missing:
        raise ValueError(
            "Indicator confluence needs setup columns from "
            "market_context.pattern_context; missing: " + ", ".join(missing)
        )


def add_reversal_confluence(df, config=None):
    """
    Chapter 12/13: confirm reversal setups with the oscillators.
    """

    cfg = dict(DEFAULT_CONFIG)
    if config:
        cfg.update(config)

    _require_setups(df, BULLISH_REVERSAL_SETUPS + BEARISH_REVERSAL_SETUPS)

    new_columns = {}

    for setup in BULLISH_REVERSAL_SETUPS:

        pattern = setup.replace("_Setup", "")

        rsi = df[setup] & (df["RSI_Window_Min"] <= cfg["rsi_oversold"])

        stochastic = (
            df[setup]
            & df["Stoch_Bull_Cross_Seen"]
            & (df["Stoch_D_Window_Min"] <= cfg["stoch_oversold"])
        )

        bollinger = df[setup] & (df["Low"] <= df["BB_Lower"])

        new_columns[f"{pattern}_RSI_Confirm"] = rsi
        new_columns[f"{pattern}_Stoch_Confirm"] = stochastic
        new_columns[f"{pattern}_BB_Confirm"] = bollinger
        new_columns[f"{pattern}_Indicator_Count"] = (
            rsi.astype(int) + stochastic.astype(int) + bollinger.astype(int)
        )

    for setup in BEARISH_REVERSAL_SETUPS:

        pattern = setup.replace("_Setup", "")

        rsi = df[setup] & (df["RSI_Window_Max"] >= cfg["rsi_overbought"])

        stochastic = (
            df[setup]
            & df["Stoch_Bear_Cross_Seen"]
            & (df["Stoch_D_Window_Max"] >= cfg["stoch_overbought"])
        )

        bollinger = df[setup] & (df["High"] >= df["BB_Upper"])

        new_columns[f"{pattern}_RSI_Confirm"] = rsi
        new_columns[f"{pattern}_Stoch_Confirm"] = stochastic
        new_columns[f"{pattern}_BB_Confirm"] = bollinger
        new_columns[f"{pattern}_Indicator_Count"] = (
            rsi.astype(int) + stochastic.astype(int) + bollinger.astype(int)
        )

    return pd.concat(
        [df, pd.DataFrame(new_columns, index=df.index)], axis=1
    )


def add_trending_confluence(df, config=None):
    """
    Chapter 14/15: confirm trending setups with the moving averages.
    """

    _require_setups(df, BULLISH_TRENDING_SETUPS + BEARISH_TRENDING_SETUPS)

    new_columns = {}

    for setup in BULLISH_TRENDING_SETUPS:

        pattern = setup.replace("_Setup", "")

        stack = df[setup] & df["MA_Trend_Bullish"]
        price = df[setup] & df["Price_Above_Fast_MA"]

        new_columns[f"{pattern}_MA_Stack_Confirm"] = stack
        new_columns[f"{pattern}_MA_Price_Confirm"] = price
        new_columns[f"{pattern}_Indicator_Count"] = (
            stack.astype(int) + price.astype(int)
        )

    for setup in BEARISH_TRENDING_SETUPS:

        pattern = setup.replace("_Setup", "")

        stack = df[setup] & ~df["MA_Trend_Bullish"]
        price = df[setup] & ~df["Price_Above_Fast_MA"]

        new_columns[f"{pattern}_MA_Stack_Confirm"] = stack
        new_columns[f"{pattern}_MA_Price_Confirm"] = price
        new_columns[f"{pattern}_Indicator_Count"] = (
            stack.astype(int) + price.astype(int)
        )

    return pd.concat(
        [df, pd.DataFrame(new_columns, index=df.index)], axis=1
    )


def add_confluence(df, config=None):
    """
    Build every setup, add the indicators, then attach confirmations.
    """

    cfg = dict(DEFAULT_CONFIG)
    if config:
        cfg.update(config)

    df = add_all_setups(df, config=cfg)
    df = add_indicator_context(df, config=cfg)
    df = add_reversal_confluence(df, config=cfg)
    df = add_trending_confluence(df, config=cfg)

    return df


def scan_confluence(df, config=None):
    """
    Return one row per setup with the indicator conditions it met.

    Count 0 means the pattern appeared but no indicator agreed; those rows are
    kept so the diagnostic can show how often that happens.
    """

    cfg = dict(DEFAULT_CONFIG)
    if config:
        cfg.update(config)

    df = add_confluence(df, config=cfg)

    families = [
        ("Reversal", "Bullish", BULLISH_REVERSAL_SETUPS),
        ("Reversal", "Bearish", BEARISH_REVERSAL_SETUPS),
        ("Trending", "Bullish", BULLISH_TRENDING_SETUPS),
        ("Trending", "Bearish", BEARISH_TRENDING_SETUPS),
    ]

    rows = []

    for family, direction, setups in families:

        for setup in setups:

            pattern = setup.replace("_Setup", "")
            hits = df[df[setup]]

            for date, candle in hits.iterrows():

                confirmations = []

                if family == "Reversal" and direction == "Bullish":
                    if candle[f"{pattern}_RSI_Confirm"]:
                        confirmations.append("RSI_Oversold")
                    if candle[f"{pattern}_Stoch_Confirm"]:
                        confirmations.append("Stoch_Oversold_Cross")
                    if candle[f"{pattern}_BB_Confirm"]:
                        confirmations.append("Below_Lower_Band")
                elif family == "Reversal":
                    if candle[f"{pattern}_RSI_Confirm"]:
                        confirmations.append("RSI_Overbought")
                    if candle[f"{pattern}_Stoch_Confirm"]:
                        confirmations.append("Stoch_Overbought_Cross")
                    if candle[f"{pattern}_BB_Confirm"]:
                        confirmations.append("Above_Upper_Band")
                else:
                    if candle[f"{pattern}_MA_Stack_Confirm"]:
                        confirmations.append("MA_10_vs_20")
                    if candle[f"{pattern}_MA_Price_Confirm"]:
                        confirmations.append("Price_vs_MA_10")

                rows.append(
                    {
                        "Signal_Date": date,
                        "Pattern": pattern,
                        "Family": family,
                        "Direction": direction,
                        "Close": candle["Close"],
                        "RSI": candle[f"RSI_{cfg['rsi_period']}"],
                        "Stoch_K": candle["Stoch_K"],
                        "Stoch_D": candle["Stoch_D"],
                        "BB_Position": candle["BB_Position"],
                        "MA_Trend": "Bullish"
                        if candle["MA_Trend_Bullish"]
                        else "Bearish",
                        "Confirmations": "|".join(confirmations),
                        "Indicator_Count": int(
                            candle[f"{pattern}_Indicator_Count"]
                        ),
                    }
                )

    columns = [
        "Signal_Date",
        "Pattern",
        "Family",
        "Direction",
        "Close",
        "RSI",
        "Stoch_K",
        "Stoch_D",
        "BB_Position",
        "MA_Trend",
        "Confirmations",
        "Indicator_Count",
    ]

    result = pd.DataFrame(rows, columns=columns)

    return result.sort_values("Signal_Date").reset_index(drop=True)
