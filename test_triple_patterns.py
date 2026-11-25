import pandas as pd

from patterns.book_triple_patterns import (
    ALL_TRIPLE_PATTERNS,
    BULLISH_REVERSAL,
    BULLISH_CONTINUATION,
    BEARISH_REVERSAL,
    BEARISH_CONTINUATION,
    INVALIDATION_COLUMN,
    REQUIRED_ENVIRONMENT,
)
from market_context.pattern_context import add_triple_setups

FORWARD_SESSIONS = 5

df = pd.read_csv("nifty_data.csv", index_col="Date", parse_dates=True)

results = add_triple_setups(df)

print("=" * 100)
print("CHAPTER 9-10 THREE-STICK DIAGNOSTIC")
print("=" * 100)

print(f"\nCandles analysed: {len(results)}")
print(f"Date range: {results.index.min().date()} to {results.index.max().date()}")

print("\n" + "-" * 100)
print("SHAPES vs SETUPS (each pattern is dated on its completing day)")
print("-" * 100)
print(
    "Reversal patterns need a trend to reverse; continuation patterns need the\n"
    "trend they confirm. A shape outside its environment is not a setup."
)

print(f"\n{'pattern':36s} {'group':14s} {'shape':>6s} {'setup':>6s}  needs")

group_labels = [
    ("reversal", BULLISH_REVERSAL),
    ("continuation", BULLISH_CONTINUATION),
    ("reversal", BEARISH_REVERSAL),
    ("continuation", BEARISH_CONTINUATION),
]

for label, group in group_labels:
    for pattern in group:
        shape = int(results[pattern].sum())
        setup = int(results[f"{pattern}_Setup"].sum())
        print(
            f"{pattern:36s} {label:14s} {shape:6d} {setup:6d}  "
            f"{REQUIRED_ENVIRONMENT[pattern]}"
        )
    print()

print("-" * 100)
print(
    f"OUTCOME OF SETUPS (break of the book's failure level within "
    f"{FORWARD_SESSIONS} sessions, and move in the signal's direction)"
)
print("-" * 100)

summary = []
details = []

for pattern in ALL_TRIPLE_PATTERNS:

    hits = results[results[f"{pattern}_Setup"]]
    level_column = INVALIDATION_COLUMN[pattern]
    bullish = pattern.startswith("Bullish")

    broken = 0
    moves = []

    for date, row in hits.iterrows():

        position = results.index.get_loc(date)
        forward = results.iloc[position + 1: position + 1 + FORWARD_SESSIONS]
        if forward.empty:
            continue

        level = row[level_column]

        if bullish:
            hit = bool((forward["Low"] < level).any())
            move = (forward["Close"].iloc[-1] / row["Close"] - 1) * 100
        else:
            hit = bool((forward["High"] > level).any())
            move = (row["Close"] / forward["Close"].iloc[-1] - 1) * 100

        broken += int(hit)
        moves.append(move)

        details.append(
            {
                "Signal_Date": date.date(),
                "Pattern": pattern,
                "Dir": "Bull" if bullish else "Bear",
                "Environment": row["Market_Environment"],
                "Close": round(row["Close"], 2),
                "Invalidation": round(level, 2),
                "Broken": "yes" if hit else "no",
                f"Move_{FORWARD_SESSIONS}d_%": round(move, 2),
            }
        )

    if moves:
        summary.append(
            {
                "Pattern": pattern,
                "Setups": len(moves),
                "Level_Broken": broken,
                f"Avg_{FORWARD_SESSIONS}d_%": round(sum(moves) / len(moves), 2),
            }
        )

if summary:
    print("\n" + pd.DataFrame(summary).to_string(index=False))
else:
    print("\nNo three-stick setups found.")

print("\n" + "-" * 100)
print("SETUP DETAIL")
print("-" * 100)

if details:
    print("\n" + pd.DataFrame(details).to_string(index=False))
else:
    print("\nNo three-stick setups found.")
