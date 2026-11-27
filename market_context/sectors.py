"""Industry / sector pulse for the Indian market.

Built on the NIFTY sectoral indices that Yahoo Finance carries (Bank, IT,
Pharma, FMCG, Auto, Metal, Energy, Realty, PSU Bank, Infra). For a completed
session we report how each sector did on the day, over the past week and over
the past month/quarter/half-year, and which ones are leading or lagging.

Nothing here touches detection or the backtest; it is a descriptive backdrop
for the daily digest.
"""

from __future__ import annotations

import os

import numpy as np
import pandas as pd

SECTOR_TICKERS = {
    "Bank": "^NSEBANK",
    "IT": "^CNXIT",
    "Pharma": "^CNXPHARMA",
    "FMCG": "^CNXFMCG",
    "Auto": "^CNXAUTO",
    "Metal": "^CNXMETAL",
    "Energy": "^CNXENERGY",
    "Realty": "^CNXREALTY",
    "PSU Bank": "^CNXPSUBANK",
    "Infra": "^CNXINFRA",
}

# Display name -> safe column name.
def _col(name):
    return name.replace(" ", "_")

SECTOR_COLUMNS = {name: _col(name) for name in SECTOR_TICKERS}

SECTOR_PATH = "sector_context.csv"

WINDOWS = (("1D", 1), ("1W", 5), ("1M", 21), ("3M", 63), ("6M", 126))


def _flatten_columns(frame):
    if isinstance(frame.columns, pd.MultiIndex):
        frame = frame.copy()
        frame.columns = frame.columns.get_level_values(0)
    return frame


def fetch_sector_history(path=SECTOR_PATH, refresh=False):
    """Load the sectoral close series, downloading when needed."""

    if os.path.exists(path) and not refresh:
        try:
            frame = pd.read_csv(path, index_col="Date", parse_dates=True)
            return frame.sort_index()
        except Exception:
            pass

    import yfinance as yf

    series = []

    for name, ticker in SECTOR_TICKERS.items():
        try:
            raw = yf.download(
                ticker, period="max", interval="1d", auto_adjust=False, progress=False
            )
        except Exception:
            continue

        if raw is None or raw.empty:
            continue

        raw = _flatten_columns(raw)

        if "Close" not in raw.columns:
            continue

        close = raw["Close"].rename(_col(name))
        close.index = pd.to_datetime(close.index).tz_localize(None)
        series.append(close)

    if not series:
        if os.path.exists(path):
            try:
                return pd.read_csv(path, index_col="Date", parse_dates=True).sort_index()
            except Exception:
                pass
        return pd.DataFrame()

    frame = pd.concat(series, axis=1).sort_index()
    frame = frame[~frame.index.duplicated(keep="last")]

    try:
        frame.to_csv(path, index_label="Date")
    except Exception:
        pass

    return frame


def _position_for(series_index, session):
    session = pd.Timestamp(session).normalize()
    eligible = series_index[series_index <= session]
    if len(eligible) == 0:
        return None
    return int(series_index.get_loc(eligible[-1]))


def _pct_change(series, position, n):
    if position is None or position - n < 0:
        return None

    prior = series.iloc[position - n]
    current = series.iloc[position]

    if pd.isna(prior) or pd.isna(current) or prior == 0:
        return None

    return float(current / prior - 1)


def _nifty_returns(nifty_df, session):
    if nifty_df is None or nifty_df.empty:
        return {}

    try:
        close = nifty_df["Close"]
    except KeyError:
        return {}

    pos = _position_for(close.index, session)

    if pos is None:
        return {}

    out = {}

    for label, n in WINDOWS:
        out[label] = _pct_change(close, pos, n)

    return out


def sector_read(session, nifty_df=None, refresh=False):
    """Return a compact sector pulse for one completed session."""

    try:
        history = fetch_sector_history(refresh=refresh)
    except Exception:
        history = fetch_sector_history(refresh=False)

    if history is None or history.empty:
        return {"available": False, "lines": [], "rows": []}

    position = _position_for(history.index, session)

    if position is None:
        return {"available": False, "lines": [], "rows": []}

    nifty_rets = _nifty_returns(nifty_df, session)

    rows = []

    for name, col in SECTOR_COLUMNS.items():

        if col not in history.columns:
            continue

        series = history[col]
        rets = {}

        for label, n in WINDOWS:
            rets[label] = _pct_change(series, position, n)

        rel_m1 = None

        if rets["1M"] is not None and nifty_rets.get("1M") is not None:
            rel_m1 = rets["1M"] - nifty_rets["1M"]

        rows.append(
            {
                "name": name,
                "returns": rets,
                "rel_1m": rel_m1,
            }
        )

    if not rows:
        return {"available": False, "lines": [], "rows": []}

    # Rank by 1-month return, falling back to 1-day when missing.
    def sort_key(row):
        value = row["returns"].get("1M")

        if value is None:
            value = row["returns"].get("1D")

        return value if value is not None else 0.0

    ordered = sorted(rows, key=sort_key, reverse=True)

    leaders = ordered[:3]
    laggards = ordered[-3:]
    laggards = list(reversed(laggards))

    up_today = sum(
        1 for row in rows if (row["returns"].get("1D") or 0) > 0
    )

    def fmt_pct(value):
        if value is None:
            return "n/a"

        return f"{value * 100:+.1f}%"

    def entry(row):
        return (
            f"{row['name']} {fmt_pct(row['returns'].get('1D'))}/"
            f"{fmt_pct(row['returns'].get('1M'))}"
        )

    lines = []

    lines.append(
        "Leaders: " + ", ".join(entry(row) for row in leaders)
    )
    lines.append(
        "Laggards: " + ", ".join(entry(row) for row in laggards)
    )
    lines.append(
        f"Breadth: {up_today} of {len(rows)} sectors green on the day"
    )

    # Most out/under-performing vs NIFTY over a month, if available.
    relative = [row for row in rows if row.get("rel_1m") is not None]

    if relative:
        best = max(relative, key=lambda row: row["rel_1m"])
        worst = min(relative, key=lambda row: row["rel_1m"])

        if best["rel_1m"] > 0.02 or worst["rel_1m"] < -0.02:
            lines.append(
                f"vs NIFTY (1M): {best['name']} "
                f"{best['rel_1m'] * 100:+.1f}pp · "
                f"{worst['name']} {worst['rel_1m'] * 100:+.1f}pp"
            )

    return {
        "available": True,
        "rows": ordered,
        "leaders": [row["name"] for row in leaders],
        "laggards": [row["name"] for row in laggards],
        "lines": lines,
    }
