import pandas as pd

from market_context.pattern_context import add_pattern_setups
from evaluation.confirmation import add_hammer_hanging_man_confirmation

df = pd.read_csv("nifty_data.csv", index_col="Date", parse_dates=True)

results = add_pattern_setups(df)
results = add_hammer_hanging_man_confirmation(results)

print("=" * 90)
print("CHAPTER 6 CONTEXT PATTERN DIAGNOSTIC")
print("=" * 90)

print(f"\nCandles analysed: {len(results)}")
print(f"Date range: {results.index.min().date()} to {results.index.max().date()}")

print("\n" + "-" * 90)
print("MARKET ENVIRONMENT (as known before each session)")
print("-" * 90)
print(results["Market_Environment"].value_counts().to_string())

print("\n" + "-" * 90)
print("SHAPES vs SETUPS")
print("-" * 90)
print(
    "A shape outside its environment is not a setup. The book treats those\n"
    "as no signal at all."
)

pairs = [
    ("Regular_Doji", None),
    ("Long_Legged_Doji", "Long_Legged_Doji_Setup"),
    ("Spinning_Top", "Spinning_Top_Setup"),
    ("Bullish_Belt_Hold", "Bullish_Belt_Hold_Setup"),
    ("Bearish_Belt_Hold", "Bearish_Belt_Hold_Setup"),
    ("Long_Lower_Shadow_Shape", None),
    ("Hammer_Setup", "Hammer_Setup"),
    ("Hanging_Man_Setup", "Hanging_Man_Setup"),
]

for shape, setup in pairs:
    shape_count = int(results[shape].sum())
    setup_count = int(results[setup].sum()) if setup else shape_count
    label = setup if setup else shape
    print(f"{label:34s} shape={shape_count:3d}  setup={setup_count:3d}")

print("\n" + "-" * 90)
print("SETUPS DETAIL")
print("-" * 90)

setup_rows = []

for _, row in results.iterrows():

    fired = []

    if row["Hammer_Setup"]:
        fired.append(("Hammer", "Bullish", "Hammer_Confirmed", row["Low"]))
    if row["Hanging_Man_Setup"]:
        fired.append(("Hanging_Man", "Bearish", "Hanging_Man_Confirmed", row["High"]))
    if row["Bullish_Belt_Hold_Setup"]:
        fired.append(("Bullish_Belt_Hold", "Bullish", None, row["Low"]))
    if row["Bearish_Belt_Hold_Setup"]:
        fired.append(("Bearish_Belt_Hold", "Bearish", None, row["High"]))
    if row["Long_Legged_Doji_Setup"]:
        fired.append(
            ("Long_Legged_Doji", row["Long_Legged_Doji_Setup_Direction"], None, None)
        )
    if row["Spinning_Top_Setup"]:
        fired.append(
            ("Spinning_Top", row["Spinning_Top_Setup_Direction"], None, None)
        )

    for name, direction, confirmed_column, level in fired:
        setup_rows.append(
            {
                "Date": row.name.date(),
                "Setup": name,
                "Direction": direction,
                "Environment": row["Market_Environment"],
                "Trend_Score": row["Trend_Score"],
                "Close": round(row["Close"], 2),
                "Confirmed": (
                    "yes"
                    if confirmed_column and row[confirmed_column]
                    else ("no" if confirmed_column else "-")
                ),
                "Invalidation": round(level, 2) if level is not None else None,
            }
        )

if setup_rows:
    print("\n" + pd.DataFrame(setup_rows).to_string(index=False))
else:
    print("\nNo Chapter 6 setups found.")

print("\n" + "-" * 90)
print("CONFIRMATION SUMMARY (hammer / hanging man only)")
print("-" * 90)

for label, setup, confirmed, broken in [
    ("Hammer", "Hammer_Setup", "Hammer_Confirmed", "Hammer_Low_Broken"),
    (
        "Hanging_Man",
        "Hanging_Man_Setup",
        "Hanging_Man_Confirmed",
        "Hanging_Man_High_Broken",
    ),
]:
    setups = results[results[setup]]
    print(
        f"{label:12s} setups={len(setups):3d}  "
        f"confirmed={int(setups[confirmed].sum()):3d}  "
        f"extreme broken next session={int(setups[broken].sum()):3d}"
    )

print("\n" + "-" * 90)
print("THRESHOLD SENSITIVITY (belt holds)")
print("-" * 90)
print(
    "The book asks for the open to equal the extreme; daily index data almost\n"
    "never prints that. This shows how far a small opening band moves the\n"
    "counts (default 0.02 = open within 2% of the day's range)."
)

for ratio in [0.02, 0.05, 0.10]:

    relaxed = add_pattern_setups(
        df, config={"belt_hold_open_tolerance_ratio": ratio}
    )

    print(
        f"\nopen band={ratio:.2f}  "
        f"Bullish_Belt_Hold={int(relaxed['Bullish_Belt_Hold'].sum()):3d} "
        f"(setups {int(relaxed['Bullish_Belt_Hold_Setup'].sum()):2d})  "
        f"Bearish_Belt_Hold={int(relaxed['Bearish_Belt_Hold'].sum()):3d} "
        f"(setups {int(relaxed['Bearish_Belt_Hold_Setup'].sum()):2d})"
    )

print("\n" + "-" * 90)
print("RANGE-BOUND SHAPES IGNORED (the book's 'do nothing' case)")
print("-" * 90)

range_bound = results["Market_Environment"] == "Range_Bound"
print(
    f"Spinning tops in range-bound markets: "
    f"{int((results['Spinning_Top'] & range_bound).sum())}"
)
print(
    f"Long legged dojis in range-bound markets: "
    f"{int((results['Long_Legged_Doji'] & range_bound).sum())}"
)
print(f"Total range-bound sessions: {int(range_bound.sum())}")
