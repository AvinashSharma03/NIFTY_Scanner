
import pandas as pd

from patterns.hanging_man import detect_hanging_man

nifty = pd.read_csv(
    "nifty_data.csv",
    index_col="Date",
    parse_dates=True
)

results = detect_hanging_man(nifty)

hanging_men = results[results["Hanging_Man_Setup"]]

print("\nHanging Man setups detected:", len(hanging_men))

print(
    results[results["Hanging_Man_Shape"]][
        [
            "Hanging_Man_Shape",
            "Market_Environment",
            "Hanging_Man_Setup"
        ]
    ].to_string()
)
