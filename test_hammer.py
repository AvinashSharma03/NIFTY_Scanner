
import pandas as pd

from patterns.hammer import detect_hammer

df = pd.read_csv("nifty_data.csv", index_col="Date", parse_dates=True)

results = detect_hammer(df)

hammers = results[results["Hammer_Shape"]]


for date in hammers.index:

    position = results.index.get_loc(date)

    previous_5 = results.iloc[position - 5:position]
    previous_10 = results.iloc[position - 10:position]

    hammer_low = results.loc[date, "Low"]

    high_5 = previous_5["High"].max()
    low_5 = previous_5["Low"].min()

    high_10 = previous_10["High"].max()
    low_10 = previous_10["Low"].min()

    decline_5 = (hammer_low / high_5 - 1) * 100
    decline_10 = (hammer_low / high_10 - 1) * 100

    print("\n", date.date())

    print(f"Previous 5-session high: {high_5:.2f}")
    print(f"Previous 5-session low:  {low_5:.2f}")
    print(f"Previous 10-session high: {high_10:.2f}")
    print(f"Previous 10-session low:  {low_10:.2f}")

    print(f"High-to-Hammer-low decline (5 sessions): {decline_5:.2f}%")
    print(f"High-to-Hammer-low decline (10 sessions): {decline_10:.2f}%")

for date in hammers.index:

    position = results.index.get_loc(date)

    previous_candles = results.iloc[max(0, position - 10):position]

    print("\n" + "=" * 90)
    print(f"HAMMER CANDIDATE: {date.date()}")
    print("=" * 90)

    print(
        previous_candles[
            ["Open", "High", "Low", "Close"]
        ].round(2).to_string()
    )


print("\n\nHAMMER CONFIRMATION ANALYSIS")

for date in hammers.index:

    position = results.index.get_loc(date)

    hammer = results.iloc[position]
    next_candles = results.iloc[position + 1:position + 6]

    print("\n" + "=" * 80)
    print(f"HAMMER DATE: {date.date()}")
    print(f"Hammer High: {hammer['High']:.2f}")
    print(f"Hammer Low:  {hammer['Low']:.2f}")
    print("=" * 80)

    print(
        next_candles[
            ["Open", "High", "Low", "Close"]
        ].round(2).to_string()
    )

    if not next_candles.empty:

        print(
            f"\nNext 5-session highest high: "
            f"{next_candles['High'].max():.2f}"
        )

        print(
            f"Next 5-session lowest low: "
            f"{next_candles['Low'].min():.2f}"
        )

        print(
            f"Next session close: "
            f"{next_candles['Close'].iloc[0]:.2f}"
        )
