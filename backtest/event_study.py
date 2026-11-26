"""
Full-history event study for every pattern the scanner can produce.

This is deliberately an event study, not a trading system:

* Entry is the NEXT session's open after the pattern completes, so the signal
  day's close is never used as a fill.
* Exit is the book's failure level (a stop) or a fixed holding period,
  whichever comes first. The stop is filled at the level, or at the open when
  the session gaps through it.
* Returns are net of a configurable round-trip cost.
* Signals are compared with random entries of the same direction mix and
  holding period, and with the same costs, so a positive average is not
  mistaken for an edge.

Regime and macro columns are descriptive, not causal:

* Event windows are chosen by hand around well-known shocks. Labelling them is
  ex post, even though the dates were public at the time.
* India VIX, USD/INR and Brent are merged point-in-time with a forward fill.
  Percentiles use a trailing window, shifted one session, so the split does
  not read the future.

Data limit: Yahoo's ^NSEI series starts 2007-09-17. NSE's own history starts
in 1995, but there is no free daily file for the earlier years, so this is
19+ years rather than 25.
"""

import os

import numpy as np
import pandas as pd

from evaluation.confirmation import (
    add_hammer_hanging_man_confirmation,
    add_inverted_hammer_confirmation,
)
from evaluation.indicator_confluence import add_all_setups
from market_context.trend_dynamics import add_trend_dynamics
from patterns.book_double_patterns import (
    ALL_DOUBLE_PATTERNS,
    INVALIDATION_COLUMN as DOUBLE_INVALIDATION,
)
from patterns.book_triple_patterns import (
    ALL_TRIPLE_PATTERNS,
    INVALIDATION_COLUMN as TRIPLE_INVALIDATION,
)


DEFAULT_CONFIG = {
    "history_path": "nifty_history.csv",
    "macro_path": "macro_context.csv",
    "horizons": (1, 3, 5, 10, 20),
    "primary_horizon": 5,
    # Round-trip cost in basis points. 5 bps is generous for NIFTY futures and
    # optimistic for a retail ETF; change it and rerun.
    "cost_bps": 5.0,
    "bootstrap_iterations": 2000,
    "seed": 7,
    "dedupe_overlapping": True,
    # None keeps every signal; "Weekly"/"Monthly" keeps only setups whose
    # direction agrees with that higher-timeframe bias.
    "htf_filter": None,
    "timeframes": ("Weekly", "Monthly"),
    # The daily alert downloads the macro series so the backdrop is current;
    # the backtest keeps using the cached file.
    "macro_refresh": False,
}

MACRO_TICKERS = {
    "^INDIAVIX": "VIX_Close",
    "INR=X": "INR_Close",
    "BZ=F": "Brent_Close",
}

# Exogenous windows. Overlaps are resolved by the first match.
REGIMES = [
    ("GFC", "2008-01-01", "2009-06-30"),
    ("Euro_Debt", "2011-07-01", "2012-01-31"),
    ("Taper_Tantrum", "2013-05-01", "2013-09-30"),
    ("Election_2014", "2014-04-01", "2014-06-30"),
    ("China_Devaluation", "2015-08-01", "2016-02-29"),
    ("Demonetisation", "2016-11-01", "2017-03-31"),
    ("ILFS_Credit", "2018-08-01", "2019-02-28"),
    ("COVID", "2020-02-01", "2020-06-30"),
    ("Rate_Hikes_Ukraine", "2022-01-01", "2022-06-30"),
    ("Election_2024", "2024-04-01", "2024-06-30"),
    ("Tariff_Shock_2025", "2025-01-01", "2025-06-30"),
]

# The book's next-open confirmations, which are known when the entry is made.
# Neck line confirmation uses the entry day's close, so applying it here would
# be look-ahead; those setups are left unconfirmed.
CONFIRMATION_COLUMN = {
    "Hammer_Setup": "Hammer_Confirmed",
    "Hanging_Man_Setup": "Hanging_Man_Confirmed",
    "Bullish_Inverted_Hammer_Setup": "Bullish_Inverted_Hammer_Confirmed",
    "Bearish_Inverted_Hammer_Setup": "Bearish_Inverted_Hammer_Confirmed",
}

SINGLE_SETUPS = [
    ("Hammer_Setup", "Bullish", "Low", "single"),
    ("Hanging_Man_Setup", "Bearish", "High", "single"),
    ("Bullish_Belt_Hold_Setup", "Bullish", "Low", "single"),
    ("Bearish_Belt_Hold_Setup", "Bearish", "High", "single"),
]


def _flatten_columns(frame):
    if isinstance(frame.columns, pd.MultiIndex):
        frame = frame.copy()
        frame.columns = frame.columns.get_level_values(0)
    return frame


def fetch_history(path="nifty_history.csv", refresh=False):
    """
    Load ^NSEI daily data, downloading and caching it when needed.
    """

    if os.path.exists(path) and not refresh:
        frame = pd.read_csv(path, index_col="Date", parse_dates=True)
        return frame.sort_index()

    import yfinance as yf

    raw = yf.download(
        "^NSEI", period="max", interval="1d", auto_adjust=False, progress=False
    )

    if raw.empty:
        raise RuntimeError("Yahoo returned no ^NSEI history")

    raw = _flatten_columns(raw)
    raw = raw[["Open", "High", "Low", "Close", "Volume"]].dropna(
        subset=["Open", "High", "Low", "Close"]
    )

    raw.index = pd.to_datetime(raw.index).tz_localize(None)
    raw = raw[~raw.index.duplicated(keep="last")].sort_index()

    raw.to_csv(path, index_label="Date")

    return raw


def fetch_macro(path="macro_context.csv", refresh=False):
    """
    Load India VIX, USD/INR and Brent, downloading and caching when needed.
    """

    if os.path.exists(path) and not refresh:
        frame = pd.read_csv(path, index_col="Date", parse_dates=True)
        return frame.sort_index()

    import yfinance as yf

    series = []

    for ticker, column in MACRO_TICKERS.items():

        raw = yf.download(
            ticker, period="max", interval="1d", auto_adjust=False, progress=False
        )

        if raw.empty:
            continue

        raw = _flatten_columns(raw)
        close = raw["Close"].rename(column)
        close.index = pd.to_datetime(close.index).tz_localize(None)
        series.append(close)

    if not series:
        return pd.DataFrame()

    frame = pd.concat(series, axis=1).sort_index()
    frame = frame[~frame.index.duplicated(keep="last")]

    frame.to_csv(path, index_label="Date")

    return frame


def regime_label(date):
    for label, start, end in REGIMES:
        if pd.Timestamp(start) <= date <= pd.Timestamp(end):
            return label
    return "Other"


def add_macro_context(df, config=None):
    """
    Attach trailing, point-in-time macro state and exogenous regime labels.
    """

    cfg = dict(DEFAULT_CONFIG)
    if config:
        cfg.update(config)

    try:
        macro = fetch_macro(
            cfg["macro_path"], refresh=cfg.get("macro_refresh", False)
        )
    except Exception:
        # A failed download must not lose the cached series.
        macro = fetch_macro(cfg["macro_path"])

    if not macro.empty:
        aligned = macro.reindex(df.index).ffill()
        df = df.join(aligned)

        # Trailing rank, shifted so the current session is not used.
        df["VIX_Percentile"] = (
            df["VIX_Close"]
            .rolling(252, min_periods=60)
            .rank(pct=True)
            .shift(1)
        )

        df["INR_Change_20"] = df["INR_Close"].pct_change(20).shift(1)
        df["Brent_Change_20"] = df["Brent_Close"].pct_change(20).shift(1)

        df["Macro_Stress"] = (
            (df["VIX_Percentile"] >= 0.80)
            | (df["INR_Change_20"] >= 0.03)
            | (df["Brent_Change_20"] >= 0.10)
        ).fillna(False)

    df["Regime"] = [regime_label(date) for date in df.index]

    df["Realised_Vol_20"] = (
        df["Close"].pct_change().rolling(20).std().shift(1)
    )

    df["Vol_Percentile"] = (
        df["Realised_Vol_20"]
        .rolling(504, min_periods=120)
        .rank(pct=True)
        .shift(1)
    )

    df["Vol_Regime"] = "Medium"
    df.loc[df["Vol_Percentile"] <= 0.33, "Vol_Regime"] = "Low"
    df.loc[df["Vol_Percentile"] >= 0.66, "Vol_Regime"] = "High"

    return df


def collect_signals(df, htf_filter=None):
    """
    One row per setup, with the book's failure level for that pattern.

    `htf_filter` optionally keeps only setups whose direction agrees with the
    named higher-timeframe bias ("Weekly" or "Monthly").
    """

    signals = []

    def add(setup, direction, level_column, family, pattern):

        hits = df[df[setup]]

        confirmation = CONFIRMATION_COLUMN.get(setup)
        if confirmation and confirmation in df.columns:
            hits = hits[hits[confirmation]]

        if htf_filter:

            agreement = f"{setup}_Agree_{htf_filter}"

            if agreement not in df.columns:
                raise ValueError(
                    f"Missing higher-timeframe column {agreement}; "
                    "add_all_setups must run before collect_signals."
                )

            hits = hits[hits[agreement].fillna(False)]

        for date, candle in hits.iterrows():

            level = candle[level_column]

            if pd.isna(level):
                continue

            signals.append(
                {
                    "Signal_Date": date,
                    "Setup": setup,
                    "Pattern": pattern,
                    "Direction": direction,
                    "Family": family,
                    "Invalidation": float(level),
                    "Environment": candle.get("Market_Environment", ""),
                    "Regime": candle.get("Regime", "Other"),
                    "Vol_Regime": candle.get("Vol_Regime", "Medium"),
                    "Macro_Stress": bool(candle.get("Macro_Stress", False)),
                    "HTF_Weekly_Agree": bool(
                        candle.get(f"{setup}_Agree_Weekly", False)
                    ),
                    "HTF_Monthly_Agree": bool(
                        candle.get(f"{setup}_Agree_Monthly", False)
                    ),
                    "HTF_Agree_Both": bool(
                        candle.get(f"{setup}_Agree_Both", False)
                    ),
                    "Trend_Flip": candle.get("Trend_Flip", ""),
                    "Trend_Dynamics": candle.get("Trend_Dynamics", "Steady"),
                    "Acceleration_Direction": candle.get(
                        "Acceleration_Direction", "Flat"
                    ),
                    "Sudden_Acceleration": bool(
                        candle.get("Sudden_Acceleration", False)
                    ),
                    "Recent_Sudden_Reversal": bool(
                        candle.get("Recent_Sudden_Reversal", False)
                    ),
                }
            )

    for setup, direction, level_column, family in SINGLE_SETUPS:
        if setup in df.columns:
            add(setup, direction, level_column, family, setup.replace("_Setup", ""))

    for pattern in ALL_DOUBLE_PATTERNS:
        setup = f"{pattern}_Setup"
        if setup in df.columns:
            add(
                setup,
                "Bullish" if pattern.startswith("Bullish") else "Bearish",
                DOUBLE_INVALIDATION[pattern],
                "double",
                pattern,
            )

    for pattern in ALL_TRIPLE_PATTERNS:
        setup = f"{pattern}_Setup"
        if setup in df.columns:
            add(
                setup,
                "Bullish" if pattern.startswith("Bullish") else "Bearish",
                TRIPLE_INVALIDATION[pattern],
                "triple",
                pattern,
            )

    return signals


def simulate(df, signals, horizon, cost_bps, return_stats=False):
    """
    Enter at the next open, stop at the book's failure level, exit at the
    close `horizon - 1` sessions later.
    """

    open_price = df["Open"].to_numpy()
    high = df["High"].to_numpy()
    low = df["Low"].to_numpy()
    close = df["Close"].to_numpy()

    positions = {date: i for i, date in enumerate(df.index)}
    cost = cost_bps / 10000

    rows = []
    skipped = 0

    for signal in signals:

        position = positions.get(signal["Signal_Date"])

        if position is None:
            continue

        entry_index = position + 1
        exit_index = position + horizon

        if exit_index >= len(df) or entry_index >= len(df):
            continue

        entry = open_price[entry_index]

        if entry <= 0:
            continue

        bullish = signal["Direction"] == "Bullish"
        level = signal["Invalidation"]

        # Do not enter when the next open has already failed the pattern.
        if bullish and entry <= level:
            skipped += 1
            continue
        if not bullish and entry >= level:
            skipped += 1
            continue

        exit_price = close[exit_index]
        exit_reason = "time"
        exit_date = df.index[exit_index]

        for i in range(entry_index, exit_index + 1):

            if bullish and low[i] <= level:
                exit_price = min(open_price[i], level)
                exit_reason = "stop"
                exit_date = df.index[i]
                break

            if not bullish and high[i] >= level:
                exit_price = max(open_price[i], level)
                exit_reason = "stop"
                exit_date = df.index[i]
                break

        # Time exit is recorded separately so the stop-based result can be
        # compared with a no-stop baseline on the same footing.
        time_exit = close[exit_index]

        if bullish:
            gross = exit_price / entry - 1
            time_gross = time_exit / entry - 1
            adverse = 1 - low[entry_index: exit_index + 1].min() / entry
        else:
            gross = (entry - exit_price) / entry
            time_gross = (entry - time_exit) / entry
            adverse = high[entry_index: exit_index + 1].max() / entry - 1

        rows.append(
            {
                "Signal_Date": signal["Signal_Date"],
                "Entry_Date": df.index[entry_index],
                "Exit_Date": exit_date,
                "Setup": signal.get("Setup", ""),
                "Pattern": signal["Pattern"],
                "Direction": signal["Direction"],
                "Family": signal["Family"],
                "Horizon": horizon,
                "Entry": entry,
                "Exit": exit_price,
                "Gross_Return": gross,
                "Net_Return": gross - cost,
                "Time_Return": time_gross,
                "Net_Time_Return": time_gross - cost,
                "Exit_Reason": exit_reason,
                "Adverse_Excursion": adverse,
                "Environment": signal["Environment"],
                "Regime": signal["Regime"],
                "Vol_Regime": signal["Vol_Regime"],
                "Macro_Stress": signal["Macro_Stress"],
                "HTF_Weekly_Agree": signal.get("HTF_Weekly_Agree", False),
                "HTF_Monthly_Agree": signal.get("HTF_Monthly_Agree", False),
                "HTF_Agree_Both": signal.get("HTF_Agree_Both", False),
                "Trend_Flip": signal.get("Trend_Flip", ""),
                "Trend_Dynamics": signal.get("Trend_Dynamics", "Steady"),
                "Acceleration_Direction": signal.get(
                    "Acceleration_Direction", "Flat"
                ),
                "Sudden_Acceleration": signal.get(
                    "Sudden_Acceleration", False
                ),
                "Recent_Sudden_Reversal": signal.get(
                    "Recent_Sudden_Reversal", False
                ),
            }
        )

    columns = [
        "Signal_Date",
        "Entry_Date",
        "Exit_Date",
        "Setup",
        "Pattern",
        "Direction",
        "Family",
        "Horizon",
        "Entry",
        "Exit",
        "Gross_Return",
        "Net_Return",
        "Time_Return",
        "Net_Time_Return",
        "Exit_Reason",
        "Adverse_Excursion",
        "Environment",
        "Regime",
        "Vol_Regime",
        "Macro_Stress",
        "HTF_Weekly_Agree",
        "HTF_Monthly_Agree",
        "HTF_Agree_Both",
        "Trend_Flip",
        "Trend_Dynamics",
        "Acceleration_Direction",
        "Sudden_Acceleration",
        "Recent_Sudden_Reversal",
    ]

    frame = pd.DataFrame(rows, columns=columns)

    if return_stats:
        return frame, skipped

    return frame


def summarise(trades):
    """
    Headline statistics for a set of trades.
    """

    if trades.empty:
        return {
            "Trades": 0,
            "Win_Rate_%": np.nan,
            "Avg_Net_%": np.nan,
            "Median_Net_%": np.nan,
            "Std_%": np.nan,
            "Profit_Factor": np.nan,
            "Stop_Rate_%": np.nan,
            "Avg_Adverse_%": np.nan,
            "Avg_Time_%": np.nan,
        }

    net = trades["Net_Return"]

    wins = net[net > 0]
    losses = net[net < 0]

    gross_profit = wins.sum()
    gross_loss = abs(losses.sum())

    return {
        "Trades": len(trades),
        "Win_Rate_%": (net > 0).mean() * 100,
        "Avg_Net_%": net.mean() * 100,
        "Median_Net_%": net.median() * 100,
        "Std_%": net.std() * 100,
        "Profit_Factor": gross_profit / gross_loss if gross_loss else np.inf,
        "Stop_Rate_%": (trades["Exit_Reason"] == "stop").mean() * 100,
        "Avg_Adverse_%": trades["Adverse_Excursion"].mean() * 100,
        "Avg_Time_%": trades["Net_Time_Return"].mean() * 100,
    }


def dedupe_overlapping(trades):
    """
    Keep one trade per pattern at a time, so overlapping signals from the same
    pattern are not counted as independent evidence.
    """

    if trades.empty:
        return trades

    kept = []

    for _, group in trades.sort_values("Entry_Date").groupby("Pattern"):

        last_exit = None

        for _, trade in group.iterrows():
            if last_exit is None or trade["Entry_Date"] > last_exit:
                kept.append(trade)
                last_exit = trade["Exit_Date"]

    return pd.DataFrame(kept).sort_values("Entry_Date").reset_index(drop=True)


def random_baseline(df, trades, horizon, cost_bps, iterations=2000, seed=7):
    """
    Random entries with the same long/short mix, horizon and costs.
    """

    if trades.empty:
        return {}

    open_price = df["Open"].to_numpy()
    close = df["Close"].to_numpy()

    max_entry = len(df) - horizon

    if max_entry <= 1:
        return {}

    long_share = (trades["Direction"] == "Bullish").mean()
    count = len(trades)

    rng = np.random.default_rng(seed)
    cost = cost_bps / 10000

    means = np.empty(iterations)

    for iteration in range(iterations):

        entries = rng.integers(0, max_entry, size=count)
        directions = rng.random(count) < long_share

        entry_price = open_price[entries]
        exit_price = close[entries + horizon - 1]

        long_returns = exit_price / entry_price - 1
        short_returns = 1 - exit_price / entry_price

        returns = np.where(directions, long_returns, short_returns) - cost
        means[iteration] = returns.mean()

    observed = trades["Net_Time_Return"].mean()

    upper = (means >= observed).mean()
    lower = (means <= observed).mean()
    p_value = min(upper, lower) * 2

    return {
        "Observed_Mean_%": observed * 100,
        "Baseline_Mean_%": means.mean() * 100,
        "Baseline_5th_%": np.percentile(means, 5) * 100,
        "Baseline_95th_%": np.percentile(means, 95) * 100,
        "Two_Sided_p": min(p_value, 1.0),
    }


def run_backtest(df=None, config=None, context_config=None):
    """
    Run the whole event study and return the pieces the diagnostic prints.

    `context_config` overrides the trend lookbacks/weights (used by the
    lookback sweep); `config["htf_filter"]` restricts entries to setups that
    agree with the named higher timeframe.
    """

    cfg = dict(DEFAULT_CONFIG)
    if config:
        cfg.update(config)

    if df is None:
        df = fetch_history(cfg["history_path"])

    df = add_all_setups(
        df,
        context_config=context_config,
        timeframes=cfg["timeframes"],
    )
    df = add_hammer_hanging_man_confirmation(df)
    df = add_inverted_hammer_confirmation(df)
    df = add_trend_dynamics(df)
    df = add_macro_context(df, config=cfg)

    signals = collect_signals(df, htf_filter=cfg["htf_filter"])

    horizon_frames = []
    skipped = {}

    for horizon in cfg["horizons"]:
        frame, count = simulate(
            df, signals, horizon, cfg["cost_bps"], return_stats=True
        )
        horizon_frames.append(frame)
        skipped[horizon] = count

    all_trades = pd.concat(horizon_frames, ignore_index=False)

    primary = all_trades[
        all_trades["Horizon"] == cfg["primary_horizon"]
    ].copy()

    if cfg["dedupe_overlapping"]:
        primary = dedupe_overlapping(primary)

    pattern_rows = []

    for pattern, group in primary.groupby("Pattern"):
        row = {"Pattern": pattern}
        row.update(summarise(group))
        pattern_rows.append(row)

    pattern_summary = pd.DataFrame(pattern_rows)

    if not pattern_summary.empty:
        pattern_summary = pattern_summary.sort_values(
            "Trades", ascending=False
        ).reset_index(drop=True)

    regime_rows = []

    for regime, group in primary.groupby("Regime"):
        row = {"Regime": regime}
        row.update(summarise(group))
        regime_rows.append(row)

    regime_summary = pd.DataFrame(regime_rows)

    vol_rows = []

    for regime, group in primary.groupby("Vol_Regime"):
        row = {"Vol_Regime": regime}
        row.update(summarise(group))
        vol_rows.append(row)

    vol_summary = pd.DataFrame(vol_rows)

    primary = primary.assign(Year=primary["Entry_Date"].dt.year)

    year_rows = []

    for year, group in primary.groupby("Year"):
        row = {"Year": year}
        row.update(summarise(group))
        year_rows.append(row)

    year_summary = pd.DataFrame(year_rows)

    family_rows = []

    for family, group in primary.groupby("Family"):
        row = {"Family": family}
        row.update(summarise(group))
        family_rows.append(row)

    family_summary = pd.DataFrame(family_rows)

    baseline = random_baseline(
        df,
        primary,
        cfg["primary_horizon"],
        cfg["cost_bps"],
        cfg["bootstrap_iterations"],
        cfg["seed"],
    )

    return {
        "data": df,
        "signals": signals,
        "trades": all_trades,
        "primary": primary,
        "overall": summarise(primary),
        "pattern_summary": pattern_summary,
        "family_summary": family_summary,
        "skipped": skipped,
        "regime_summary": regime_summary,
        "vol_summary": vol_summary,
        "year_summary": year_summary,
        "baseline": baseline,
        "config": cfg,
        "context_config": context_config,
    }
