import pandas as pd

from evaluation.indicator_confluence import (
    BEARISH_REVERSAL_SETUPS,
    BEARISH_TRENDING_SETUPS,
    BULLISH_REVERSAL_SETUPS,
    BULLISH_TRENDING_SETUPS,
    DEFAULT_CONFIG,
    add_confluence,
    scan_confluence,
)

df = pd.read_csv("nifty_data.csv", index_col="Date", parse_dates=True)

results = add_confluence(df)
details = scan_confluence(df)

rsi_column = f"RSI_{DEFAULT_CONFIG['rsi_period']}"

print("=" * 100)
print("CHAPTERS 12-15 INDICATOR CONFLUENCE DIAGNOSTIC")
print("=" * 100)

print(f"\nCandles analysed: {len(results)}")
print(f"Date range: {results.index.min().date()} to {results.index.max().date()}")

print("\n" + "-" * 100)
print("LATEST INDICATOR SNAPSHOT")
print("-" * 100)

latest = results.iloc[-1]
print(
    f"Close {latest['Close']:.2f}  "
    f"RSI {latest[rsi_column]:.2f} ({latest['RSI_State']})  "
    f"Stoch K/D {latest['Stoch_K']:.2f}/{latest['Stoch_D']:.2f} "
    f"({latest['Stoch_State']})  "
    f"BB {latest['BB_Position']}  "
    f"SMA_10 {latest['SMA_10']:.2f}  SMA_20 {latest['SMA_20']:.2f}"
)

print(
    f"\nIndicator ranges: RSI {results[rsi_column].min():.2f} to "
    f"{results[rsi_column].max():.2f}; "
    f"Stoch %K {results['Stoch_K'].min():.2f} to "
    f"{results['Stoch_K'].max():.2f}"
)

print("\n" + "-" * 100)
print("SETUPS AND CONFIRMATIONS")
print("-" * 100)
print(
    "Reversal setups are confirmed by an RSI extreme, a stochastic cross at an\n"
    "extreme, or a close beyond a Bollinger band. Trending setups are confirmed\n"
    "by price versus the 10-day average and the 10/20-day stack."
)

families = [
    ("reversal", "Bullish", BULLISH_REVERSAL_SETUPS),
    ("reversal", "Bearish", BEARISH_REVERSAL_SETUPS),
    ("trending", "Bullish", BULLISH_TRENDING_SETUPS),
    ("trending", "Bearish", BEARISH_TRENDING_SETUPS),
]

print(
    f"\n{'pattern':36s} {'family':10s} {'dir':8s} {'setups':>6s} "
    f"{'any':>5s} {'high':>5s} {'avg':>5s}"
)

totals = {"setups": 0, "any": 0, "high": 0}

for family, direction, setups in families:
    for setup in setups:

        pattern = setup.replace("_Setup", "")
        pattern_rows = details[details["Pattern"] == pattern]

        count = len(pattern_rows)
        any_confirmed = int((pattern_rows["Indicator_Count"] >= 1).sum())
        high_confirmed = int((pattern_rows["Indicator_Count"] >= 2).sum())
        average = (
            pattern_rows["Indicator_Count"].mean() if count else float("nan")
        )

        totals["setups"] += count
        totals["any"] += any_confirmed
        totals["high"] += high_confirmed

        if count:
            print(
                f"{pattern:36s} {family:10s} {direction:8s} {count:6d} "
                f"{any_confirmed:5d} {high_confirmed:5d} {average:5.2f}"
            )

print(
    f"\nTotal setups {totals['setups']}  "
    f"with at least one indicator {totals['any']}  "
    f"with two or more {totals['high']}"
)

print("\n" + "-" * 100)
print("SETUPS WITH INDICATOR CONFIRMATION (most recent 30)")
print("-" * 100)

confirmed = details[details["Indicator_Count"] >= 1].copy()

if confirmed.empty:
    print("\nNo indicator-confirmed setups found.")
else:
    confirmed["Signal_Date"] = confirmed["Signal_Date"].dt.date
    confirmed["RSI"] = confirmed["RSI"].round(2)
    confirmed["Stoch_K"] = confirmed["Stoch_K"].round(2)
    confirmed["Stoch_D"] = confirmed["Stoch_D"].round(2)
    confirmed["Close"] = confirmed["Close"].round(2)
    print("\n" + confirmed.tail(30).to_string(index=False))

print("\n" + "-" * 100)
print("SETUPS WITH NO INDICATOR AGREEMENT")
print("-" * 100)

unconfirmed = details[details["Indicator_Count"] == 0]

if unconfirmed.empty:
    print("\nEvery setup had at least one indicator agree.")
else:
    print(
        f"\n{len(unconfirmed)} of {len(details)} setups "
        f"({len(unconfirmed) / len(details) * 100:.1f}%) had no indicator "
        "agreement."
    )
