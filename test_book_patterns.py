import pandas as pd

from patterns.book_patterns import detect_book_patterns, scan_book_patterns

df = pd.read_csv("nifty_data.csv", index_col="Date", parse_dates=True)

results = detect_book_patterns(df)
detected = scan_book_patterns(df)

print("=" * 90)
print("CHAPTER 5 SINGLE-STICK PATTERN DIAGNOSTIC")
print("=" * 90)

print(f"\nCandles analysed: {len(results)}")
print(f"Date range: {results.index.min().date()} to {results.index.max().date()}")

print("\n" + "-" * 90)
print("DETECTION COUNTS")
print("-" * 90)

counts = [
    "Long_White_Candle",
    "White_Marubozu_Full",
    "White_Marubozu_Closing",
    "White_Marubozu_Opening",
    "White_Marubozu",
    "Dragonfly_Doji",
    "Long_Black_Candle",
    "Black_Marubozu_Full",
    "Black_Marubozu_Closing",
    "Black_Marubozu_Opening",
    "Black_Marubozu",
    "Gravestone_Doji",
]

for name in counts:
    print(f"{name:26s} {int(results[name].sum()):4d}")

print("\n" + "-" * 90)
print("DETECTED PATTERNS")
print("-" * 90)

if detected.empty:
    print("\nNo Chapter 5 patterns detected.")
else:
    display = detected.copy()
    display["Date"] = display["Date"].dt.date
    display["Body_Ratio"] = display["Body_Ratio"].round(3)
    display["Upper_Shadow_Ratio"] = display["Upper_Shadow_Ratio"].round(3)
    display["Lower_Shadow_Ratio"] = display["Lower_Shadow_Ratio"].round(3)
    for column in ["Open", "High", "Low", "Close", "Invalidation_Level"]:
        display[column] = display[column].round(2)

    print("\n" + display.to_string(index=False))

print("\n" + "-" * 90)
print("THRESHOLD SENSITIVITY (Doji variants)")
print("-" * 90)
print(
    "The book gives no numbers for the Doji variants, so this shows how the\n"
    "counts move with the small-shadow threshold (default 0.10)."
)

for ratio in [0.10, 0.15, 0.20]:

    relaxed = detect_book_patterns(df, config={"short_shadow_ratio": ratio})

    print(
        f"\nshort_shadow_ratio={ratio:.2f}  "
        f"Dragonfly_Doji={int(relaxed['Dragonfly_Doji'].sum()):3d}  "
        f"Gravestone_Doji={int(relaxed['Gravestone_Doji'].sum()):3d}"
    )

print("\n" + "-" * 90)
print("NEXT-SESSION FOLLOW-THROUGH")
print("-" * 90)

for date, candle in detected.iterrows():

    position = results.index.get_loc(candle["Date"])

    if position + 1 >= len(results):
        print(f"\n{candle['Date'].date()} {candle['Pattern']}: no next session yet.")
        continue

    next_candle = results.iloc[position + 1]

    if candle["Direction"] == "Bullish":
        move = (next_candle["Close"] / candle["Close"] - 1) * 100
        held = next_candle["Low"] >= candle["Invalidation_Level"]
    else:
        move = (next_candle["Close"] / candle["Close"] - 1) * 100
        held = next_candle["High"] <= candle["Invalidation_Level"]

    print(
        f"{candle['Date'].date()} {candle['Pattern']:22s} "
        f"{candle['Direction']:8s} "
        f"next close move {move:+6.2f}%  "
        f"invalidated: {'no' if held else 'yes'}"
    )
