DEFAULT_WEIGHTS = {
    "2W": 40,
    "1M": 30,
    "3M": 20,
    "6M": 10,
}

DEFAULT_THRESHOLD = 50


def calculate_trend_score(df, weights=None, threshold=DEFAULT_THRESHOLD):
    """Weight the prior-session trends into one market-context label."""

    weights = dict(DEFAULT_WEIGHTS if weights is None else weights)

    df = df.copy()

    # Calculate score using the previous session's trends
    df["Trend_Score"] = 0

    for period, weight in weights.items():

        trend = df[f"Prior_Trend_{period}"]

        score = trend.map({
            "Bearish": weight,
            "Bullish": -weight,
            "Sideways": 0
        }).fillna(0)

        df["Trend_Score"] += score

    # Classify the preceding market context
    df["Trend_Context"] = "Neutral"

    df.loc[
        df["Trend_Score"] >= threshold,
        "Trend_Context"
    ] = "Bearish"

    df.loc[
        df["Trend_Score"] <= -threshold,
        "Trend_Context"
    ] = "Bullish"

    return df
