"""
Sudden trend reversals and accelerations.

The environment classifier answers "which way is the trend?" This module asks
"is it changing right now?" Two events are defined:

* Sudden reversal: the SMMA-20 slope changes sign while the trend it is
  leaving was already unusually strong (its absolute slope sits in the top
  third of the trailing year).
* Sudden acceleration: the change in that slope is in the top fifth of its
  trailing year, in either direction.

Both use only data available at the signal session's close, and the trailing
percentiles are shifted, so the flags can gate a next-open entry without
look-ahead. Percentiles and windows are our choices; the book has no rule for
this.
"""

import numpy as np
import pandas as pd

from indicators.moving_averages import add_moving_averages


DEFAULT_CONFIG = {
    "fast_window": 10,
    "slow_window": 20,
    "rank_window": 252,
    "min_periods": 60,
    "reversal_percentile": 0.70,
    "acceleration_percentile": 0.80,
}


def add_trend_dynamics(df, config=None):
    """Add trend-flip, reversal-strength and acceleration columns."""

    cfg = dict(DEFAULT_CONFIG)
    if config:
        cfg.update(config)

    if "SMMA_20" not in df.columns:
        df = add_moving_averages(df)
    else:
        df = df.copy()

    close = df["Close"]
    smma = df["SMMA_20"]

    slope = smma - smma.shift(cfg["fast_window"])
    prior_slope = slope.shift(1)

    flip_up = (slope > 0) & (prior_slope <= 0) & prior_slope.notna()
    flip_down = (slope < 0) & (prior_slope >= 0) & prior_slope.notna()

    df["Trend_Flip"] = ""
    df.loc[flip_up, "Trend_Flip"] = "Bullish"
    df.loc[flip_down, "Trend_Flip"] = "Bearish"
    df["Trend_Flip_Flag"] = flip_up | flip_down

    # How strong the move being reversed was, as a trailing percentile. This
    # uses price momentum rather than the slope: the slope is crossing zero at
    # a flip by definition, so ranking it there would almost never be high.
    strength = (
        close.pct_change(cfg["fast_window"])
        .abs()
        .rolling(cfg["rank_window"], min_periods=cfg["min_periods"])
        .rank(pct=True)
        .shift(1)
    )

    df["Prior_Trend_Strength"] = strength

    df["Sudden_Reversal"] = (
        df["Trend_Flip_Flag"] & (strength >= cfg["reversal_percentile"])
    ).fillna(False).astype(bool)

    previous_slope = (
        smma.shift(cfg["fast_window"]) - smma.shift(cfg["slow_window"])
    )

    acceleration = (slope - previous_slope) / close

    df["Trend_Acceleration"] = acceleration

    df["Acceleration_Direction"] = "Flat"
    df.loc[acceleration > 0, "Acceleration_Direction"] = "Up"
    df.loc[acceleration < 0, "Acceleration_Direction"] = "Down"

    acceleration_rank = (
        acceleration.abs()
        .rolling(cfg["rank_window"], min_periods=cfg["min_periods"])
        .rank(pct=True)
        .shift(1)
    )

    df["Acceleration_Percentile"] = acceleration_rank

    df["Sudden_Acceleration"] = (
        acceleration_rank >= cfg["acceleration_percentile"]
    ).fillna(False).astype(bool)

    df["Trend_Dynamics"] = "Steady"
    df.loc[df["Sudden_Acceleration"], "Trend_Dynamics"] = "Sudden_Acceleration"
    df.loc[df["Sudden_Reversal"], "Trend_Dynamics"] = "Sudden_Reversal"

    # A pattern rarely completes on the exact session the slope flips, so also
    # expose how recently the last sudden reversal happened. A three-session
    # window keeps the condition usable without pretending it is the same day.
    sessions_since = []
    last = np.nan

    for is_reversal in df["Sudden_Reversal"].to_numpy():

        if is_reversal:
            last = 0
        elif not np.isnan(last):
            last += 1

        sessions_since.append(last)

    df["Sessions_Since_Sudden_Reversal"] = sessions_since

    df["Recent_Sudden_Reversal"] = (
        df["Sessions_Since_Sudden_Reversal"] <= 2
    ).fillna(False).astype(bool)

    return df
