
def add_candle_metrics(df):

    df = df.copy()

    df["Body"] = abs(df["Close"] - df["Open"])

    df["Lower_Wick"] = (
        df[["Open", "Close"]].min(axis=1) - df["Low"]
    )

    df["Upper_Wick"] = (
        df["High"] - df[["Open", "Close"]].max(axis=1)
    )

    df["Range"] = df["High"] - df["Low"]

    return df


def add_long_lower_shadow_shape(df):

    df = add_candle_metrics(df)

    safe_body = df["Body"].clip(lower=0.000001)

    lower_wick_condition = (
        df["Lower_Wick"] >= 2 * safe_body
    )

    upper_wick_condition = (
        df["Upper_Wick"] <= 0.5 * safe_body
    )

    body_position_condition = (
        (df["Range"] > 0) &
        (df["Body"] / df["Range"] <= 0.35) &
        (
            df[["Open", "Close"]].min(axis=1)
            >= df["Low"] + 0.65 * df["Range"]
        )
    )

    df["Long_Lower_Shadow_Shape"] = (
        lower_wick_condition &
        upper_wick_condition &
        body_position_condition
    )

    return df


def add_long_upper_shadow_shape(df):

    df = add_candle_metrics(df)

    safe_body = df["Body"].clip(lower=0.000001)

    upper_wick_condition = (
        df["Upper_Wick"] >= 2 * safe_body
    )

    lower_wick_condition = (
        df["Lower_Wick"] <= 0.5 * safe_body
    )

    body_position_condition = (
        (df["Range"] > 0) &
        (df["Body"] / df["Range"] <= 0.35) &
        (
            df[["Open", "Close"]].max(axis=1)
            <= df["Low"] + 0.35 * df["Range"]
        )
    )

    df["Long_Upper_Shadow_Shape"] = (
        upper_wick_condition &
        lower_wick_condition &
        body_position_condition
    )

    return df
