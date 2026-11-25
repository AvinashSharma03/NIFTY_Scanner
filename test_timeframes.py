import pandas as pd

from backtest.event_study import run_backtest, summarise
from market_context.timeframe_context import (
    resample_ohlc,
    timeframe_pattern_counts,
)

pd.set_option("display.width", 200)

results = run_backtest()

data = results["data"]
primary = results["primary"]

print("=" * 110)
print("HIGHER-TIMEFRAME ALIGNMENT")
print("=" * 110)

weekly_bars = resample_ohlc(data, "W-FRI")
monthly_bars = resample_ohlc(data, "ME")

print(f"\nDaily sessions: {len(data)}")
print(f"Weekly bars: {len(weekly_bars)}   Monthly bars: {len(monthly_bars)}")
print(
    "Bias is close versus a 20-bar average plus 4-bar momentum, shifted one "
    "completed bar,\nso a daily setup only sees a finished weekly/monthly bar."
)

print("\n" + "-" * 110)
print("AGREEMENT COVERAGE OF DE-DUPLICATED TRADES")
print("-" * 110)

for label, column in [
    ("Weekly", "HTF_Weekly_Agree"),
    ("Monthly", "HTF_Monthly_Agree"),
    ("Both", "HTF_Agree_Both"),
]:

    share = primary[column].mean() * 100

    print(f"{label:8s} agreed {share:5.1f}% of {len(primary)} trades")

print("\n" + "-" * 110)
print("RESULT WITH AND WITHOUT WEEKLY AGREEMENT")
print("-" * 110)

rows = []

for label, column in [
    ("Weekly", "HTF_Weekly_Agree"),
    ("Monthly", "HTF_Monthly_Agree"),
    ("Both", "HTF_Agree_Both"),
]:

    for agreed, group in primary.groupby(column):

        stats = summarise(group)

        rows.append(
            {
                "Filter": label,
                "Agreed": bool(agreed),
                "Trades": stats["Trades"],
                "Win_Rate_%": stats["Win_Rate_%"],
                "Avg_Net_%": stats["Avg_Net_%"],
                "Profit_Factor": stats["Profit_Factor"],
                "Stop_Rate_%": stats["Stop_Rate_%"],
                "Avg_Time_%": stats["Avg_Time_%"],
            }
        )

print("\n" + pd.DataFrame(rows).round(2).to_string(index=False))

print("\n" + "-" * 110)
print("WEEKLY AGREEMENT BY PATTERN FAMILY")
print("-" * 110)

rows = []

for (family, agreed), group in primary.groupby(
    ["Family", "HTF_Weekly_Agree"]
):

    stats = summarise(group)

    rows.append(
        {
            "Family": family,
            "Agreed": bool(agreed),
            "Trades": stats["Trades"],
            "Win_Rate_%": stats["Win_Rate_%"],
            "Avg_Net_%": stats["Avg_Net_%"],
            "Profit_Factor": stats["Profit_Factor"],
        }
    )

print("\n" + pd.DataFrame(rows).round(2).to_string(index=False))

print("\n" + "-" * 110)
print("PATTERNS DETECTED DIRECTLY ON HIGHER-TIMEFRAME BARS")
print("-" * 110)

for label, rule in [("Weekly", "W-FRI"), ("Monthly", "ME")]:

    counts = timeframe_pattern_counts(data, rule)
    hits = counts[counts["Bars"] > 0]

    print(
        f"\n{label}: {len(hits)} of {len(counts)} directional patterns fired, "
        f"{int(hits['Bars'].sum())} hits in total"
    )

    print(hits.head(8).to_string(index=False))

print(
    "\nDirect higher-timeframe detection is reported for completeness. It is "
    "not used to gate\nthe daily study: the thin bar count would make most "
    "patterns untestable."
)
