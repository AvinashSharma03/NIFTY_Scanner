import numpy as np
import pandas as pd

from backtest.event_study import DEFAULT_CONFIG, run_backtest

pd.set_option("display.width", 160)

results = run_backtest()

data = results["data"]
primary = results["primary"]

print("=" * 110)
print("FULL-HISTORY EVENT STUDY")
print("=" * 110)

print(f"\nSessions: {len(data)}")
print(f"Coverage: {data.index.min().date()} to {data.index.max().date()}")
print(
    "Source: Yahoo ^NSEI. Free daily history begins in September 2007, so this "
    "is\n19+ years, not 25; the 1995-2007 index history is not freely available."
)

years = (data.index.max() - data.index.min()).days / 365.25

cagr = (data["Close"].iloc[-1] / data["Close"].iloc[0]) ** (1 / years) - 1
volatility = data["Close"].pct_change().std() * np.sqrt(252)

print(
    f"\nBuy and hold: CAGR {cagr * 100:.2f}%  "
    f"annualised vol {volatility * 100:.2f}%  over {years:.1f} years"
)

print("\n" + "-" * 110)
print("DATA QUALITY")
print("-" * 110)

print(f"Duplicate dates: {int(data.index.duplicated().sum())}")
print(f"Rows with High < Low: {int((data['High'] < data['Low']).sum())}")
print(
    "Rows with non-positive prices: "
    f"{int(((data[['Open', 'High', 'Low', 'Close']] <= 0).any(axis=1)).sum())}"
)
print(f"Missing OHLC rows: {int(data[['Open', 'High', 'Low', 'Close']].isna().any(axis=1).sum())}")

moves = data["Close"].pct_change().abs()
print(f"Largest daily move: {moves.max() * 100:.2f}% on {moves.idxmax().date()}")
print(f"Sessions moving more than 10%: {int((moves > 0.10).sum())}")

print("\n" + "-" * 110)
print(f"SETUPS AND TRADES (primary horizon {DEFAULT_CONFIG['primary_horizon']} sessions)")
print("-" * 110)

print(f"Signals collected: {len(results['signals'])}")
print(
    "Signals skipped at the primary horizon because the next open had "
    f"already failed the pattern: {results['skipped'][DEFAULT_CONFIG['primary_horizon']]}"
)
print(f"Primary trades after de-duplicating overlaps: {len(primary)}")
print(
    "Entry is the next session's open; exit is the book's failure level or the "
    f"close after {DEFAULT_CONFIG['primary_horizon']} sessions; "
    f"costs {DEFAULT_CONFIG['cost_bps']} bps round trip."
)

overall = results["overall"]

print("\nOverall:")
for key, value in overall.items():
    if isinstance(value, float):
        print(f"  {key:18s} {value:8.2f}")
    else:
        print(f"  {key:18s} {value:8d}")

print("\n" + "-" * 110)
print("BY BLOCK")
print("-" * 110)

if not results["family_summary"].empty:
    print(
        "\n"
        + results["family_summary"][
            ["Family", "Trades", "Win_Rate_%", "Avg_Net_%", "Avg_Time_%", "Profit_Factor"]
        ]
        .round(2)
        .to_string(index=False)
    )

print("\n" + "-" * 110)
print("PER-PATTERN (at least 5 de-duplicated trades)")
print("-" * 110)

pattern_summary = results["pattern_summary"]

shown = pattern_summary[pattern_summary["Trades"] >= 5] if not pattern_summary.empty else pattern_summary

if shown.empty:
    print("\nNot enough trades per pattern.")
else:
    print(
        "\n"
        + shown[
            [
                "Pattern",
                "Trades",
                "Win_Rate_%",
                "Avg_Net_%",
                "Median_Net_%",
                "Avg_Time_%",
                "Profit_Factor",
                "Stop_Rate_%",
                "Avg_Adverse_%",
            ]
        ]
        .round(2)
        .to_string(index=False)
    )

print("\n" + "-" * 110)
print("EXOGENOUS EVENT WINDOWS")
print("-" * 110)
print(
    "Windows are hand-labelled around public shocks. They are descriptive: "
    "labelling is ex post,\nand a pattern's performance inside a window is not "
    "evidence that the event caused it."
)

if results["regime_summary"].empty:
    print("\nNo trades.")
else:
    print(
        "\n"
        + results["regime_summary"][
            ["Regime", "Trades", "Win_Rate_%", "Avg_Net_%", "Profit_Factor"]
        ]
        .round(2)
        .to_string(index=False)
    )

print("\n" + "-" * 110)
print("VOLATILITY REGIME (trailing 20-day realised vol percentile, shifted)")
print("-" * 110)

if results["vol_summary"].empty:
    print("\nNo trades.")
else:
    print(
        "\n"
        + results["vol_summary"][
            ["Vol_Regime", "Trades", "Win_Rate_%", "Avg_Net_%", "Profit_Factor"]
        ]
        .round(2)
        .to_string(index=False)
    )

print("\n" + "-" * 110)
print("MACRO STRESS SPLIT (high VIX, INR depreciation, or Brent spike)")
print("-" * 110)

for label, group in primary.groupby("Macro_Stress"):
    from backtest.event_study import summarise

    stats = summarise(group)
    print(
        f"{'Stress' if label else 'Calm':8s} trades={stats['Trades']:4d}  "
        f"win={stats['Win_Rate_%']:5.1f}%  avg={stats['Avg_Net_%']:6.2f}%  "
        f"PF={stats['Profit_Factor']:.2f}"
    )

print("\n" + "-" * 110)
print("YEAR BY YEAR")
print("-" * 110)

if results["year_summary"].empty:
    print("\nNo trades.")
else:
    print(
        "\n"
        + results["year_summary"][
            ["Year", "Trades", "Win_Rate_%", "Avg_Net_%"]
        ]
        .round(2)
        .to_string(index=False)
    )

print("\n" + "-" * 110)
print("RANDOM-ENTRY BASELINE (no stop, same count, direction mix, horizon, costs)")
print("-" * 110)

baseline = results["baseline"]

if baseline:
    for key, value in baseline.items():
        print(f"  {key:20s} {value:8.3f}")
    print(
        "\nThe observed mean here is the time-exit (no stop) return, so it is "
        "comparable with the baseline.\nA small p-value only means the mean is "
        "unusual against random entries; it does not correct for\ntesting many "
        "patterns. Treat it as a screen, not proof."
    )
else:
    print("\nBaseline unavailable.")
