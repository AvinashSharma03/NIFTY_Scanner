import pandas as pd

from backtest.context_sweep import sweep_context

pd.set_option("display.width", 200)

frame = sweep_context()

print("=" * 110)
print("TREND-LOOKBACK SWEEP")
print("=" * 110)

print(
    "\nEach row reruns the same primary-horizon event study with different "
    "session counts for\nthe four context labels. Weights stay 40/30/20/10; "
    "the label names do not change, only\nthe number of sessions behind them."
)

print("\n" + frame.round(2).to_string(index=False))

best = frame.loc[frame["Avg_Net_%"].idxmax()]
worst = frame.loc[frame["Avg_Net_%"].idxmin()]

print("\n" + "-" * 110)
print("STABILITY READ")
print("-" * 110)

print(
    f"\nBest sweep:  {best['Sweep']:9s} avg net {best['Avg_Net_%']:.2f}%  "
    f"PF {best['Profit_Factor']:.2f}  p={best['p_value']:.2f}"
)
print(
    f"Worst sweep: {worst['Sweep']:9s} avg net {worst['Avg_Net_%']:.2f}%  "
    f"PF {worst['Profit_Factor']:.2f}  p={worst['p_value']:.2f}"
)
print(
    f"Spread across sweeps: {best['Avg_Net_%'] - worst['Avg_Net_%']:.2f} "
    "percentage points per trade"
)

print(
    "\nThe sweeps share the same trades and history, so they are not "
    "independent tests. A positive\nresult that only appears in one lookback "
    "is a fitting artefact, not an edge."
)
