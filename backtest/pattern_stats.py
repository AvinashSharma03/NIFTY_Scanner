"""
Stored success rates for every pattern.

The event study computes these numbers in memory and throws them away. This
module writes them to a long-format CSV so the dashboard, the report and later
runs can compare like with like.

Every row carries a fingerprint of the run configuration, so results from
different costs, horizons, higher-timeframe filters or trend lookbacks are
never silently mixed. ``load_pattern_stats`` returns the most recent
fingerprint unless one is requested explicitly.
"""

import hashlib
import json

import pandas as pd

from backtest.event_study import dedupe_overlapping, summarise


STAT_COLUMNS = [
    "Pattern",
    "Family",
    "Direction",
    "Horizon",
    "Slice",
    "Slice_Value",
    "Trades",
    "Win_Rate_%",
    "Avg_Net_%",
    "Median_Net_%",
    "Std_%",
    "Profit_Factor",
    "Stop_Rate_%",
    "Avg_Adverse_%",
    "Avg_Time_%",
    "Data_Start",
    "Data_End",
    "Fingerprint",
    "Generated_At",
]

# Slices written for the aggregate row. Each pattern also gets its own "All"
# row and its own volatility-regime rows.
AGGREGATE_SLICES = [
    ("Family", "Family"),
    ("Vol_Regime", "Vol_Regime"),
    ("Event_Regime", "Regime"),
    ("Direction", "Direction"),
    ("Macro_Stress", "Macro_Stress"),
]


def config_fingerprint(config):
    """Short stable hash of the run configuration."""

    payload = json.dumps(config or {}, sort_keys=True, default=str)

    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:12]


def _stat_row(
    pattern,
    family,
    direction,
    horizon,
    slice_name,
    slice_value,
    group,
    context,
):
    row = {
        "Pattern": pattern,
        "Family": family,
        "Direction": direction,
        "Horizon": horizon,
        "Slice": slice_name,
        "Slice_Value": slice_value,
    }

    row.update(summarise(group))
    row.update(context)

    return row


def _slice_value(key, value):
    if key == "Macro_Stress":
        return "Stress" if value else "Calm"

    return str(value)


def compute_pattern_stats(trades, config=None, horizons=None):
    """Long-format success rates per pattern, horizon and slice."""

    if trades is None or len(trades) == 0:
        return pd.DataFrame(columns=STAT_COLUMNS)

    if horizons is None:
        horizons = sorted(trades["Horizon"].dropna().unique())

    generated_at = pd.Timestamp.now(tz="UTC")
    fingerprint = config_fingerprint(config)

    data_start = trades["Entry_Date"].min()
    data_end = trades["Entry_Date"].max()

    context = {
        "Data_Start": data_start,
        "Data_End": data_end,
        "Fingerprint": fingerprint,
        "Generated_At": generated_at,
    }

    rows = []

    for horizon in horizons:

        subset = trades[trades["Horizon"] == horizon]

        if subset.empty:
            continue

        subset = dedupe_overlapping(subset)

        for pattern, group in subset.groupby("Pattern"):

            family = group["Family"].iloc[0]
            direction = group["Direction"].iloc[0]

            rows.append(
                _stat_row(
                    pattern,
                    family,
                    direction,
                    horizon,
                    "All",
                    "",
                    group,
                    context,
                )
            )

            for regime, regime_group in group.groupby("Vol_Regime"):
                rows.append(
                    _stat_row(
                        pattern,
                        family,
                        direction,
                        horizon,
                        "Vol_Regime",
                        str(regime),
                        regime_group,
                        context,
                    )
                )

        rows.append(
            _stat_row(
                "__ALL__",
                "",
                "",
                horizon,
                "All",
                "",
                subset,
                context,
            )
        )

        for slice_name, column in AGGREGATE_SLICES:

            for value, group in subset.groupby(column):

                rows.append(
                    _stat_row(
                        "__ALL__",
                        "",
                        "",
                        horizon,
                        slice_name,
                        _slice_value(column, value),
                        group,
                        context,
                    )
                )

    frame = pd.DataFrame(rows)

    if frame.empty:
        return pd.DataFrame(columns=STAT_COLUMNS)

    return frame[STAT_COLUMNS]


def save_pattern_stats(
    stats,
    config=None,
    path="pattern_stats.csv",
    meta_path="pattern_stats_meta.json",
):
    """Write the stats CSV and a small metadata file beside it."""

    stats.to_csv(path, index=False)

    meta = {
        "fingerprint": config_fingerprint(config),
        "generated_at": pd.Timestamp.now(tz="UTC").isoformat(),
        "config": config or {},
        "rows": int(len(stats)),
    }

    if not stats.empty:
        meta["data_start"] = str(stats["Data_Start"].min())
        meta["data_end"] = str(stats["Data_End"].max())
        meta["horizons"] = sorted(
            int(value) for value in stats["Horizon"].unique()
        )

    with open(meta_path, "w", encoding="utf-8") as handle:
        json.dump(meta, handle, indent=2, default=str)

    return path


def load_pattern_stats(path="pattern_stats.csv", fingerprint=None):
    """Load one fingerprint's stats; the most recent by default."""

    frame = pd.read_csv(path)

    if frame.empty:
        return frame

    if fingerprint is None:
        latest = frame.sort_values("Generated_At").iloc[-1]["Fingerprint"]
    else:
        latest = fingerprint

    return frame[frame["Fingerprint"] == latest].reset_index(drop=True)


def rank_patterns(
    stats,
    horizon=5,
    min_trades=5,
    slice_name="All",
    slice_value="",
    include_aggregate=False,
):
    """Rank patterns by average net return for one horizon and slice."""

    if stats is None or stats.empty:
        return stats

    subset = stats[
        (stats["Horizon"] == horizon) & (stats["Slice"] == slice_name)
    ]

    values = subset["Slice_Value"].fillna("").astype(str)

    subset = subset[values == str(slice_value)]
    subset = subset[subset["Trades"] >= min_trades]

    if not include_aggregate:
        subset = subset[subset["Pattern"] != "__ALL__"]

    return subset.sort_values("Avg_Net_%", ascending=False)
