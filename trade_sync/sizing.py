"""Turn a signal plus the account state into a contract size.

Two modes, in order of preference:

* risk based - when the call has a stop, risk RISK_PER_TRADE_PCT of the balance
  between entry and stop, so one bad trade cannot take out the account;
* margin based - when there is no stop, size so the margin at LEVERAGE is
  MARGIN_PER_TRADE_PCT of the balance.

Both are then clipped by the hard caps (MAX_NOTIONAL, MAX_CONTRACTS), rounded
down to the product's lot size, and refused if the result is below one lot.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

# Contract values quoted in a currency (USD/USDT/INR) rather than in the base
# asset itself.
_QUOTE_VALUES = {"USD", "USDT", "USDC", "INR", "USDE", "DAI"}


@dataclass
class Sizing:
    contracts: int
    notional: float
    margin: float
    mode: str
    detail: str

    @property
    def ok(self) -> bool:
        return self.contracts > 0


def _float(value, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def contract_value(product: dict) -> tuple[float, bool]:
    """Return (contract_value, quoted_in_currency)."""

    value = _float(product.get("contract_value"), 0.0)
    # Delta calls this contract_unit_currency; older payloads used
    # contract_value_currency. An empty value means the unit is the base coin
    # (BTCUSD: 0.001 BTC), which is the common case for the majors.
    currency = (
        product.get("contract_unit_currency")
        or product.get("contract_value_currency")
        or ""
    ).upper()

    if value <= 0:
        return 1.0, True

    return value, currency in _QUOTE_VALUES


def contract_notional(price: float, product: dict) -> float:
    """Quote-currency value of one contract."""

    value, quoted = contract_value(product)

    if quoted:
        # e.g. contract_value 1 USD means one contract is 1 USD of exposure
        return value

    # e.g. 0.001 BTC per contract
    return value * price


def contract_risk(entry: float, stop: float, price: float, product: dict) -> float:
    """Quote-currency loss per contract if the stop is hit."""

    value, quoted = contract_value(product)
    distance = abs(entry - stop)

    if quoted:
        return distance * (value / price) if price else distance

    return distance * value


def lot_size(product: dict) -> float:
    size = _float(product.get("lot_size"), 1.0)
    return size if size > 0 else 1.0


def floor_to_lot(size: float, lot: float) -> int:
    if size <= 0 or lot <= 0:
        return 0
    return int(math.floor(size / lot + 1e-9) * lot)


def compute(
    *,
    balance: float,
    price: float,
    product: dict,
    entry: float | None,
    stop: float | None,
    risk_pct: float,
    margin_pct: float,
    leverage: float,
    max_notional: float = 0.0,
    max_contracts: float = 0.0,
) -> Sizing:
    """Contract size for one signal."""

    lot = lot_size(product)
    per_contract = contract_notional(price, product)

    if per_contract <= 0:
        return Sizing(0, 0.0, 0.0, "none", "contract value is zero")

    reference = entry if entry is not None else price
    mode = "margin"
    detail = ""

    if stop is not None and entry is not None and risk_pct > 0:
        risk_budget = balance * risk_pct / 100.0
        per_contract_risk = contract_risk(entry, stop, price, product)

        if per_contract_risk <= 0:
            return Sizing(0, 0.0, 0.0, "risk", "stop equals entry")

        raw = risk_budget / per_contract_risk
        mode = "risk"
        detail = (
            f"risk {risk_budget:.2f} / {per_contract_risk:.2f} per contract"
        )
    else:
        margin_budget = balance * margin_pct / 100.0
        raw = (margin_budget * max(leverage, 1.0)) / per_contract
        detail = (
            f"margin {margin_budget:.2f} x {max(leverage, 1.0):g} leverage"
        )

    capped_by: list[str] = []

    if max_contracts > 0 and raw > max_contracts:
        raw = max_contracts
        capped_by.append("MAX_CONTRACTS")

    if max_notional > 0 and raw * per_contract > max_notional:
        raw = max_notional / per_contract
        capped_by.append("MAX_NOTIONAL")

    contracts = floor_to_lot(raw, lot)

    if contracts <= 0:
        return Sizing(
            0,
            0.0,
            0.0,
            mode,
            f"{detail}; below one lot ({lot:g}) at {reference:g}",
        )

    notional = contracts * per_contract
    margin = notional / max(leverage, 1.0)

    if capped_by:
        detail += "; capped by " + ", ".join(capped_by)

    return Sizing(contracts, notional, margin, mode, detail)


def hard_block_reason(
    *,
    open_positions: int,
    max_open_positions: int,
    hedge: bool,
    existing_size: float,
) -> str | None:
    """Reasons not to add another position right now."""

    if existing_size and not hedge:
        return f"position already open on this product ({existing_size:g})"

    if max_open_positions > 0 and open_positions >= max_open_positions:
        return f"{open_positions} open positions, limit {max_open_positions}"

    return None
