"""
Trend-lookback sweep.

The environment gate depends on how many sessions each label uses. The
defaults are ours, so this module reruns the same event study under several
lookback sets and reports whether the result is stable or specific to one
choice.

Labels stay "2W", "1M", "3M", "6M" so every downstream column and weight keeps
working; only the session counts change.
"""

import pandas as pd

from backtest.event_study import fetch_history, run_backtest


DEFAULT_SWEEPS = {
    "short": {"2W": 5, "1M": 10, "3M": 20, "6M": 60},
    "baseline": {"2W": 10, "1M": 20, "3M": 60, "6M": 120},
    "medium": {"2W": 15, "1M": 30, "3M": 90, "6M": 180},
    "long": {"2W": 20, "1M": 60, "3M": 120, "6M": 240},
}


def sweep_context(df=None, sweeps=None, base_config=None):
    """Run one primary-horizon event study per lookback set."""

    if df is None:
        df = fetch_history()

    sweeps = dict(DEFAULT_SWEEPS if sweeps is None else sweeps)

    primary = 5

    config = {
        "horizons": (primary,),
        "primary_horizon": primary,
        # Fewer iterations than the full study: this is a stability screen,
        # not the headline p-value.
        "bootstrap_iterations": 500,
    }

    if base_config:
        config.update(base_config)

    rows = []

    for name, periods in sweeps.items():

        result = run_backtest(
            df=df.copy(),
            config=config,
            context_config={"periods": periods},
        )

        overall = result["overall"]
        baseline = result["baseline"]

        rows.append(
            {
                "Sweep": name,
                "Lookbacks": "/".join(str(value) for value in periods.values()),
                "Setups": len(result["signals"]),
                "Trades": overall["Trades"],
                "Win_Rate_%": overall["Win_Rate_%"],
                "Avg_Net_%": overall["Avg_Net_%"],
                "Profit_Factor": overall["Profit_Factor"],
                "Stop_Rate_%": overall["Stop_Rate_%"],
                "Avg_Time_%": overall["Avg_Time_%"],
                "Baseline_Mean_%": baseline.get("Baseline_Mean_%"),
                "p_value": baseline.get("Two_Sided_p"),
            }
        )

    return pd.DataFrame(rows)
