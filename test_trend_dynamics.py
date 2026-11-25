import pandas as pd

from backtest.event_study import run_backtest, summarise

pd.set_option("display.width", 200)

results = run_backtest()
primary = results["primary"].copy()
data = results["data"]

primary["Flip"] = primary["Trend_Flip"].replace("", "None")

print("=" * 110)
print("SUDDEN REVERSALS AND ACCELERATIONS")
print("=" * 110)

print("\nSignal-session counts across the full history:")

for column in ["Trend_Dynamics", "Acceleration_Direction"]:

    counts = data[column].value_counts(dropna=False)

    print(f"\n{column}:")
    print(counts.to_string())

print("\nTrend_Flip on trade signal days:")
print(primary["Flip"].value_counts().to_string())

print(
    "\nA sudden reversal needs the SMMA-20 slope to change sign while the trend "
    "it leaves was\nin the top third of its trailing year. A sudden "
    "acceleration needs the change in that\nslope to be in the top fifth. "
    "Both are our definitions."
)

print("\n" + "-" * 110)
print("TRADE RESULT BY TREND DYNAMICS")
print("-" * 110)

rows = []

for value, group in primary.groupby("Trend_Dynamics"):

    stats = summarise(group)

    rows.append(
        {
            "State": value,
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
print("TRADE RESULT BY ACCELERATION DIRECTION")
print("-" * 110)

rows = []

for value, group in primary.groupby("Acceleration_Direction"):

    stats = summarise(group)

    rows.append(
        {
            "Acceleration": value,
            "Trades": stats["Trades"],
            "Win_Rate_%": stats["Win_Rate_%"],
            "Avg_Net_%": stats["Avg_Net_%"],
            "Profit_Factor": stats["Profit_Factor"],
        }
    )

print("\n" + pd.DataFrame(rows).round(2).to_string(index=False))

print("\n" + "-" * 110)
print("SUDDEN ACCELERATION FLAG")
print("-" * 110)

rows = []

for value, group in primary.groupby("Sudden_Acceleration"):

    stats = summarise(group)

    rows.append(
        {
            "Sudden_Acceleration": bool(value),
            "Trades": stats["Trades"],
            "Win_Rate_%": stats["Win_Rate_%"],
            "Avg_Net_%": stats["Avg_Net_%"],
            "Profit_Factor": stats["Profit_Factor"],
        }
    )

print("\n" + pd.DataFrame(rows).round(2).to_string(index=False))

print("\n" + "-" * 110)
print("RECENT SUDDEN REVERSAL (pattern completed within 3 sessions of the flip)")
print("-" * 110)

rows = []

for value, group in primary.groupby("Recent_Sudden_Reversal"):

    stats = summarise(group)

    rows.append(
        {
            "Recent_Sudden_Reversal": bool(value),
            "Trades": stats["Trades"],
            "Win_Rate_%": stats["Win_Rate_%"],
            "Avg_Net_%": stats["Avg_Net_%"],
            "Profit_Factor": stats["Profit_Factor"],
            "Stop_Rate_%": stats["Stop_Rate_%"],
        }
    )

print("\n" + pd.DataFrame(rows).round(2).to_string(index=False))

print(
    "\nThese are splits of the same in-sample trades. They describe when the "
    "patterns worked,\nnot a tested trading rule; the samples in the rare "
    "states are small."
)
