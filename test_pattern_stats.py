import pandas as pd

from backtest.event_study import DEFAULT_CONFIG, run_backtest
from backtest.pattern_stats import (
    compute_pattern_stats,
    load_pattern_stats,
    rank_patterns,
    save_pattern_stats,
)

pd.set_option("display.width", 200)

results = run_backtest()

config = {
    "cost_bps": DEFAULT_CONFIG["cost_bps"],
    "horizons": list(DEFAULT_CONFIG["horizons"]),
    "primary_horizon": DEFAULT_CONFIG["primary_horizon"],
    "htf_filter": results["config"]["htf_filter"],
    "context": results["context_config"] or "default",
}

stats = compute_pattern_stats(results["trades"], config=config)
path = save_pattern_stats(stats, config=config)

print("=" * 110)
print("PATTERN SUCCESS-RATE STORE")
print("=" * 110)

print(f"\nRows written: {len(stats)} -> {path} (metadata beside it)")
print(f"Patterns: {stats['Pattern'].nunique() - 1} plus the __ALL__ aggregate")
print(f"Horizons: {sorted(stats['Horizon'].unique())}")
print(f"Slices: {sorted(stats['Slice'].unique())}")
print(f"Fingerprint: {stats['Fingerprint'].iloc[0]}")
print(f"Data: {stats['Data_Start'].min()} to {stats['Data_End'].max()}")

reloaded = load_pattern_stats()

print(f"\nReloaded rows for the latest fingerprint: {len(reloaded)}")

print("\n" + "-" * 110)
print("BEST 10 PATTERNS AT THE 5-SESSION HORIZON (at least 5 trades)")
print("-" * 110)

ranking = rank_patterns(reloaded, horizon=5, min_trades=5)

columns = [
    "Pattern",
    "Family",
    "Trades",
    "Win_Rate_%",
    "Avg_Net_%",
    "Profit_Factor",
    "Stop_Rate_%",
    "Avg_Time_%",
]

print("\n" + ranking[columns].head(10).round(2).to_string(index=False))

print("\n" + "-" * 110)
print("WORST 10 PATTERNS AT THE 5-SESSION HORIZON")
print("-" * 110)

print("\n" + ranking[columns].tail(10).round(2).to_string(index=False))

print("\n" + "-" * 110)
print("SLICE COVERAGE (aggregate row)")
print("-" * 110)

aggregate = reloaded[
    (reloaded["Pattern"] == "__ALL__")
    & (reloaded["Horizon"] == 5)
]

print(
    "\n"
    + aggregate[["Slice", "Slice_Value", "Trades", "Win_Rate_%", "Avg_Net_%"]]
    .round(2)
    .to_string(index=False)
)

print(
    "\nThe store is descriptive. Patterns with fewer than 5 trades are kept "
    "in the file but\nnot ranked, and no multiple-testing correction is "
    "applied."
)
