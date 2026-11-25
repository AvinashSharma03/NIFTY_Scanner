"""
Higher-timeframe context for daily candle setups.

The pattern modules detect on whatever bars they are given. This module adds
two things on top of the daily series:

* Weekly and monthly bias, built from completed higher-timeframe bars and
  shifted one bar so the bar being tested is never used.
* A per-setup ``*_Agree_<Timeframe>`` flag, true only when the setup's own
  direction agrees with that higher-timeframe bias.

It also exposes ``detect_timeframe_patterns`` so the same detectors can be run
on weekly or monthly bars directly, which is what the timeframe diagnostic
prints.
"""

import pandas as pd

from patterns.book_context_patterns import detect_context_patterns
from patterns.book_double_patterns import (
    ALL_DOUBLE_PATTERNS,
    detect_double_patterns,
)
from patterns.book_patterns import detect_book_patterns
from patterns.book_triple_patterns import (
    ALL_TRIPLE_PATTERNS,
    detect_triple_patterns,
)


TIMEFRAMES = {
    "Weekly": "W-FRI",
    "Monthly": "ME",
}

DEFAULT_CONFIG = {
    # Bias is close versus this many higher-timeframe bars and the change over
    # `momentum` bars. These are ours; the book has no timeframe rule.
    "sma": 20,
    "momentum": 4,
    "min_periods": 10,
}

# Chapter 6 setups either carry their direction in the name or need this map.
# The long-legged doji and spinning top have no direction of their own, so a
# higher-timeframe bias cannot agree or disagree with them; they are skipped.
SETUP_DIRECTION = {
    "Hammer_Setup": "Bullish",
    "Hanging_Man_Setup": "Bearish",
    "Bullish_Belt_Hold_Setup": "Bullish",
    "Bearish_Belt_Hold_Setup": "Bearish",
}


def setup_direction(setup):
    """Direction of a setup column, or None when the setup has none."""

    if setup.startswith("Bullish_"):
        return "Bullish"

    if setup.startswith("Bearish_"):
        return "Bearish"

    return SETUP_DIRECTION.get(setup)


def resample_ohlc(df, rule):
    """Aggregate daily OHLCV into higher-timeframe bars."""

    aggregation = {
        "Open": "first",
        "High": "max",
        "Low": "min",
        "Close": "last",
    }

    if "Volume" in df.columns:
        aggregation["Volume"] = "sum"

    frame = df.resample(rule).agg(aggregation)

    return frame.dropna(subset=["Open", "High", "Low", "Close"])


def _timeframe_bias(bars, config):
    """Bullish/Bearish/Neutral label per completed higher-timeframe bar."""

    close = bars["Close"]

    average = close.rolling(
        config["sma"], min_periods=config["min_periods"]
    ).mean()

    momentum = close.pct_change(config["momentum"])

    bias = pd.Series("Neutral", index=bars.index, dtype="object")

    bias[(close > average) & (momentum > 0)] = "Bullish"
    bias[(close < average) & (momentum < 0)] = "Bearish"

    # A bar is only known once it has completed, so the next bar uses it.
    return bias.shift(1)


def add_higher_timeframe_bias(df, timeframes=None, config=None):
    """Attach the prior completed weekly/monthly bias to every daily session."""

    cfg = dict(DEFAULT_CONFIG)
    if config:
        cfg.update(config)

    labels = list(TIMEFRAMES if timeframes is None else timeframes)

    frame = df.copy()

    for label in labels:

        if label not in TIMEFRAMES:
            raise ValueError(f"Unknown timeframe {label!r}")

        bars = resample_ohlc(df, TIMEFRAMES[label])
        bias = _timeframe_bias(bars, cfg)

        frame[f"HTF_{label}_Bias"] = bias.reindex(frame.index, method="ffill")

    return frame


def add_timeframe_alignment(df, timeframes=None):
    """Add ``*_Agree_<Timeframe>`` and combined agreement flags for setups."""

    frame = add_higher_timeframe_bias(df, timeframes=timeframes)

    labels = list(TIMEFRAMES if timeframes is None else timeframes)

    setup_columns = [name for name in frame.columns if name.endswith("_Setup")]

    # Build every column in one frame: inserting them one at a time leaves the
    # frame fragmented and triggers a PerformanceWarning on every insert.
    new_columns = {}

    for setup in setup_columns:

        direction = setup_direction(setup)

        if direction is None:
            continue

        active = frame[setup].fillna(False).astype(bool)
        agreements = []

        for label in labels:

            column = f"{setup}_Agree_{label}"

            new_columns[column] = active & (
                frame[f"HTF_{label}_Bias"] == direction
            )

            agreements.append(new_columns[column])

        combined = agreements[0]

        for other in agreements[1:]:
            combined = combined & other

        new_columns[f"{setup}_Agree_Both"] = combined

    if not new_columns:
        return frame

    return pd.concat(
        [frame, pd.DataFrame(new_columns, index=frame.index)], axis=1
    )


def detect_timeframe_patterns(df, rule="W-FRI"):
    """Run the daily pattern detectors on resampled bars."""

    bars = resample_ohlc(df, rule)

    bars = detect_book_patterns(bars)
    bars = detect_context_patterns(bars)
    bars = detect_double_patterns(bars)
    bars = detect_triple_patterns(bars)

    return bars


def timeframe_pattern_counts(df, rule="W-FRI"):
    """Count every directional pattern on the resampled bars."""

    bars = detect_timeframe_patterns(df, rule=rule)

    counts = {}

    for pattern in ALL_DOUBLE_PATTERNS + ALL_TRIPLE_PATTERNS:
        if pattern in bars.columns:
            counts[pattern] = int(bars[pattern].sum())

    return (
        pd.Series(counts, name="Bars")
        .sort_values(ascending=False)
        .rename_axis("Pattern")
        .reset_index()
    )
