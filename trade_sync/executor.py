"""Signal in, Delta order out.

The executor is the only place that places orders. It is safe by default:

* dry-run unless TRADE_EXECUTE=true or --live is passed;
* refuses calls with no stop when REQUIRE_STOP is on;
* refuses a stop or target on the wrong side of the entry;
* refuses a price that already ran past MAX_SLIPPAGE_PCT;
* refuses to stack a second position on the same product unless ALLOW_HEDGE;
* ignores a repeated call for DUPLICATE_WINDOW_MIN minutes;
* caps orders per hour, open positions, contracts and notional.

Every decision, including every refusal, is appended to
logs/trade_sync.jsonl so the group's call can be compared with what happened.
"""

from __future__ import annotations

import html
import json
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from pathlib import Path

from . import sizing
from .config import Settings
from .delta import DeltaClient, DeltaError
from .signals import Signal, parse

logger = logging.getLogger("trade_sync.executor")

TZ = timezone.utc


@dataclass
class Result:
    status: str                       # executed | dry_run | skipped | failed
    reason: str = ""
    signal: Signal | None = None
    product: str = ""
    size: int = 0
    orders: list[dict] = field(default_factory=list)
    details: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.status in ("executed", "dry_run")

    def describe(self) -> str:
        lines = [f"{self.status.upper()}: {self.reason}".rstrip()]
        signal = self.signal
        if signal is not None:
            lines.append(
                "signal  "
                f"{signal.symbol} {signal.action} {signal.side or '-'} "
                f"entry={signal.entry} stop={signal.stop} tp={signal.targets}"
            )
        if self.product:
            lines.append(f"product {self.product}  size {self.size}")
        for detail in self.details:
            lines.append(f"  - {detail}")
        for order in self.orders:
            lines.append(
                f"  order {order.get('id')} "
                f"{order.get('side')} {order.get('size')} "
                f"{order.get('order_type')} "
                f"{order.get('average_fill_price') or order.get('limit_price') or ''}"
            )
        return "\n".join(lines)


class PaperClient:
    """Stand-in when there are no API keys: no network, no orders."""


class TradeExecutor:
    def __init__(
        self,
        settings: Settings,
        client: DeltaClient | None = None,
        notifier=None,
    ):
        self.settings = settings
        self.client = client or DeltaClient(
            api_key=settings.api_key,
            api_secret=settings.api_secret,
            environment=settings.environment,
            base_url=settings.base_url or None,
        )
        self.notifier = notifier
        self.state = self._load_state()

    # -- state ------------------------------------------------------------

    def _load_state(self) -> dict:
        path: Path = self.settings.state_path
        if path.exists():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                logger.warning("Could not read %s; starting fresh", path.name)
        return {"seen": {}, "fingerprints": {}, "recent": []}

    def _save_state(self) -> None:
        self.state["seen"] = {
            key: value
            for key, value in self.state.get("seen", {}).items()
            if _age_minutes(value) < 24 * 60
        }
        self.state["fingerprints"] = {
            key: value
            for key, value in self.state.get("fingerprints", {}).items()
            if _age_minutes(value) < self.settings.duplicate_window_min
        }
        try:
            self.settings.state_path.parent.mkdir(parents=True, exist_ok=True)
            self.settings.state_path.write_text(
                json.dumps(self.state, indent=2), encoding="utf-8"
            )
        except OSError:
            logger.exception("Could not write %s", self.settings.state_path)

    # -- journal / notifications ------------------------------------------

    def _journal(self, entry: dict) -> None:
        try:
            self.settings.journal_path.parent.mkdir(parents=True, exist_ok=True)
            with self.settings.journal_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, default=str) + "\n")
        except OSError:
            logger.exception("Could not append to the journal")

    def _notify(self, text: str) -> None:
        if self.notifier is None:
            return
        try:
            self.notifier(text)
        except Exception:
            logger.exception("Notification failed")

    # -- entry point -------------------------------------------------------

    def handle_message(
        self,
        chat_id,
        message_id,
        text: str,
        sender: str = "",
        sender_name: str = "",
        is_bot: bool = False,
    ) -> Result | None:
        """Parse and act on one group message. None when it is not a call."""

        if self.settings.ignore_bots and is_bot:
            return None

        allowed = self.settings.allowed_senders
        if allowed and sender not in allowed and sender_name not in allowed:
            return None

        signal = parse(
            text,
            self.settings.symbol_map,
            self.settings.default_suffix,
        )
        if signal is None:
            return None

        key = f"{chat_id}:{message_id}" if message_id is not None else ""
        if key and key in self.state.get("seen", {}):
            return Result("skipped", "message already handled", signal)

        if sender_name:
            signal.notes.append(f"from {sender_name}")

        result = self._dispatch(signal, chat_id, message_id)

        if self.settings.live and key:
            self.state.setdefault("seen", {})[key] = _now()
            self._save_state()

        self._journal(
            {
                "at": _now(),
                "status": result.status,
                "reason": result.reason,
                "chat_id": str(chat_id),
                "message_id": message_id,
                "sender": sender_name or sender,
                "raw": signal.raw,
                "signal": signal.to_dict(),
                "product": result.product,
                "size": result.size,
                "orders": [
                    {
                        "id": order.get("id"),
                        "side": order.get("side"),
                        "size": order.get("size"),
                        "type": order.get("order_type"),
                        "stop_price": order.get("stop_price"),
                        "limit_price": order.get("limit_price"),
                    }
                    for order in result.orders
                ],
                "details": result.details,
            }
        )

        logger.info(
            "%s %s %s size=%s (%s)",
            result.status,
            signal.symbol,
            signal.side or signal.action,
            result.size,
            result.reason,
        )

        return result

    # -- routing -----------------------------------------------------------

    def _dispatch(self, signal: Signal, chat_id, message_id) -> Result:
        if signal.confidence < self.settings.min_confidence:
            return Result(
                "skipped", f"confidence {signal.confidence} too low", signal
            )

        if signal.action == "close":
            return self._close(signal)

        return self._open(signal, chat_id, message_id)

    # -- closing -----------------------------------------------------------

    def _close(self, signal: Signal) -> Result:
        product, error = self._find_product(signal.symbol)
        if not product:
            return Result("skipped", f"product lookup failed: {error}", signal)

        signal.symbol = product["symbol"]
        product_id = int(product["id"])

        if not self.settings.live:
            return Result(
                "dry_run",
                "would close the position",
                signal,
                product=signal.symbol,
            )

        try:
            position = self.client.position(product_id)
        except DeltaError as exc:
            return Result("failed", f"position lookup: {exc}", signal, signal.symbol)

        size = abs(float((position or {}).get("size") or 0))
        if size <= 0:
            return Result("skipped", "no open position to close", signal, signal.symbol)

        side = "sell" if float(position.get("size")) > 0 else "buy"

        try:
            self.client.cancel_product_orders(product_id)
        except DeltaError:
            logger.warning("Could not cancel resting orders for %s", signal.symbol)

        try:
            order = self.client.close_position(product_id, int(size), side)
        except DeltaError as exc:
            return Result("failed", f"close rejected: {exc}", signal, signal.symbol)

        result = Result(
            "executed",
            f"closed {size:g} {signal.symbol}",
            signal,
            signal.symbol,
            int(size),
            [order],
        )
        self._notify(
            "<b>Position closed</b>\n"
            f"{html.escape(signal.symbol)} {side} {size:g} contracts"
        )
        return result

    # -- opening -----------------------------------------------------------

    def _open(self, signal: Signal, chat_id, message_id) -> Result:
        issues = signal.problems()
        if issues:
            return Result("skipped", "; ".join(issues), signal)

        if self.settings.require_stop and signal.stop is None:
            return Result(
                "skipped",
                "no stop loss in the call (REQUIRE_STOP=true)",
                signal,
            )

        if self._rate_limited():
            return Result("skipped", "hourly signal cap reached", signal)

        fingerprint = signal.fingerprint()
        if fingerprint in self.state.get("fingerprints", {}):
            return Result("skipped", "duplicate call inside the window", signal)

        product, error = self._find_product(signal.symbol)
        if not product:
            return Result("skipped", f"product lookup failed: {error}", signal)

        symbol = product["symbol"]
        signal.symbol = symbol
        product_id = int(product["id"])

        price = self._price(symbol, signal)
        if price is None:
            return Result(
                "skipped", "no market price available", signal, symbol
            )

        # Guard against a stale or already-run call.
        reference = signal.entry if signal.entry is not None else price
        drift = abs(price - reference) / reference * 100 if reference else 0.0
        if signal.entry is not None and drift > self.settings.max_slippage_pct:
            return Result(
                "skipped",
                f"price {price:g} is {drift:.2f}% from the stated entry "
                f"{signal.entry:g} (max {self.settings.max_slippage_pct:g}%)",
                signal,
                symbol,
            )

        balance, asset = self._balance()
        if balance <= 0:
            return Result(
                "skipped", f"no usable {asset or 'margin'} balance", signal, symbol
            )

        existing = 0.0
        open_positions = 0

        if self.settings.live:
            try:
                positions = [
                    p for p in self.client.positions() if float(p.get("size") or 0)
                ]
                open_positions = len(positions)
                for position in positions:
                    if int(position.get("product_id") or 0) == product_id:
                        existing = float(position.get("size") or 0)
            except DeltaError as exc:
                return Result("failed", f"position lookup: {exc}", signal, symbol)

        blocked = sizing.hard_block_reason(
            open_positions=open_positions,
            max_open_positions=self.settings.max_open_positions,
            hedge=self.settings.hedge,
            existing_size=existing,
        )
        if blocked:
            return Result("skipped", blocked, signal, symbol)

        plan = sizing.compute(
            balance=balance,
            price=price,
            product=product,
            entry=signal.entry if signal.entry is not None else price,
            stop=signal.stop,
            risk_pct=self.settings.risk_pct,
            margin_pct=self.settings.margin_pct,
            leverage=self.settings.leverage,
            max_notional=self.settings.max_notional,
            max_contracts=self.settings.max_contracts,
        )

        if not plan.ok:
            return Result(
                "skipped",
                f"size below the minimum (one lot = {sizing.lot_size(product):g}): "
                f"{plan.detail}",
                signal,
                symbol,
            )

        details = [
            f"market {price:g}, balance {balance:.2f} {asset}",
            f"{plan.mode} sizing: {plan.detail}",
            f"notional {plan.notional:.2f}, margin about {plan.margin:.2f}",
        ]
        if reference and abs(price - reference) > 1e-9:
            details.append(
                f"entry drift {drift:.2f}% from the call's {reference:g}"
            )

        if not self.settings.live:
            return Result(
                "dry_run",
                f"would {signal.side} {plan.contracts} {symbol}",
                signal,
                symbol,
                plan.contracts,
                details=details,
            )

        return self._execute(signal, product, plan, price, details, chat_id, message_id)

    def _execute(
        self,
        signal: Signal,
        product: dict,
        plan: sizing.Sizing,
        price: float,
        details: list[str],
        chat_id,
        message_id,
    ) -> Result:
        symbol = product["symbol"]
        product_id = int(product["id"])
        side = signal.side
        exit_side = "sell" if side == "buy" else "buy"
        tick = float(product.get("tick_size") or 0)

        entry_order_type = self.settings.entry_order_type
        limit_price = None

        if entry_order_type == "limit" and signal.entry is not None:
            limit_price = _quantise(
                signal.entry,
                tick,
                ROUND_FLOOR if side == "buy" else ROUND_CEILING,
            )

        client_id = f"ts-{chat_id}-{message_id}-{int(time.time())}"[:40]

        try:
            entry_order = self.client.place_order(
                product_id=product_id,
                size=plan.contracts,
                side=side,
                order_type="limit_order" if limit_price else "market_order",
                limit_price=limit_price,
                time_in_force="ioc" if limit_price else None,
                client_order_id=client_id,
            )
        except DeltaError as exc:
            result = Result("failed", f"entry rejected: {exc}", signal, symbol, 0, details=details)
            self._notify(
                f"<b>Entry rejected</b>\n{html.escape(symbol)} {side} "
                f"{plan.contracts}\n{html.escape(str(exc))}"
            )
            return result

        orders = [entry_order]
        order_id = entry_order.get("id")

        # Exits are placed immediately for the requested size; if the entry
        # fills smaller, Delta trims a reduce-only order to the position.
        filled = self._filled_size(product_id, order_id, plan.contracts)
        details.append(f"entry order {order_id}, filled {filled}")

        problems: list[str] = []

        if signal.stop is not None:
            stop_price = _quantise(
                signal.stop,
                tick,
                ROUND_FLOOR if side == "buy" else ROUND_CEILING,
            )
            try:
                orders.append(
                    self.client.place_stop_loss(
                        product_id, filled, exit_side, stop_price
                    )
                )
                details.append(f"stop loss at {stop_price:g}")
            except DeltaError as exc:
                problems.append(f"stop loss rejected: {exc}")

        if signal.targets:
            target = _quantise(
                signal.targets[0],
                tick,
                ROUND_FLOOR if side == "buy" else ROUND_CEILING,
            )
            try:
                orders.append(
                    self.client.place_take_profit(
                        product_id, filled, exit_side, target
                    )
                )
                details.append(f"take profit at {target:g}")
            except DeltaError as exc:
                problems.append(f"take profit rejected: {exc}")

        reason = f"{side} {filled} {symbol} at market"
        if problems:
            reason += " (with problems)"
            details.extend(problems)

        result = Result("executed", reason, signal, symbol, filled, orders, details)

        self.state.setdefault("recent", []).append(_now())
        self.state.setdefault("fingerprints", {})[signal.fingerprint()] = _now()
        self._save_state()

        lines = [
            "<b>Trade executed</b>",
            f"{html.escape(symbol)} <b>{side}</b> {filled} contracts",
            f"entry ~{price:g}",
        ]
        if signal.stop is not None:
            lines.append(f"stop {signal.stop:g}")
        if signal.targets:
            lines.append(
                "targets " + ", ".join(f"{t:g}" for t in signal.targets)
            )
        lines.append(f"risk {self.settings.risk_pct:g}% of {self.settings.margin_asset or 'balance'}")
        if problems:
            lines.append("WARNING: " + "; ".join(problems))
        self._notify("\n".join(lines))

        logger.info(
            "Executed %s %s %s at %s (orders %s)",
            side,
            filled,
            symbol,
            price,
            [o.get("id") for o in orders],
        )
        return result

    # -- small helpers -----------------------------------------------------

    def _find_product(self, symbol: str) -> tuple[dict | None, str]:
        try:
            product = self.client.find_product(symbol)
        except Exception as exc:  # network, DNS, HTTP error page
            logger.warning("Product lookup for %s failed: %s", symbol, exc)
            return None, str(exc)
        if not product:
            return None, f"{symbol} is not listed on Delta"
        return product, ""

    def _price(self, symbol: str, signal: Signal) -> float | None:
        try:
            return self.client.mark_price(symbol)
        except Exception:
            return signal.entry

    def _balance(self) -> tuple[float, str]:
        if not self.settings.live:
            return self.settings.paper_balance, "paper"
        try:
            return self.client.margin_balance(self.settings.margin_asset)
        except DeltaError as exc:
            logger.error("Balance lookup failed: %s", exc)
            return 0.0, ""

    def _filled_size(self, product_id: int, order_id, requested: int) -> int:
        """Best-effort filled size; market orders usually fill immediately."""

        if order_id is None:
            return requested

        for _ in range(4):
            try:
                order = self.client.order(order_id)
            except DeltaError:
                break

            size = order.get("size")
            unfilled = order.get("unfilled_size")

            if size is not None and unfilled is not None:
                filled = int(size) - int(unfilled)
                if filled > 0:
                    return filled
            if order.get("state") in ("closed", "filled"):
                return int(size or requested)

            time.sleep(0.25)

        return requested

    def _rate_limited(self) -> bool:
        if self.settings.max_signals_per_hour <= 0:
            return False

        cutoff = time.time() - 3600
        recent = []
        for stamp in self.state.get("recent", []):
            try:
                parsed = datetime.fromisoformat(stamp).timestamp()
            except (TypeError, ValueError):
                continue
            if parsed >= cutoff:
                recent.append(stamp)

        self.state["recent"] = recent
        return len(recent) >= self.settings.max_signals_per_hour


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------


def _now() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


def _age_minutes(stamp: str) -> float:
    try:
        then = datetime.fromisoformat(stamp)
    except (TypeError, ValueError):
        return 1e9
    if then.tzinfo is None:
        then = then.replace(tzinfo=TZ)
    return (datetime.now(TZ) - then).total_seconds() / 60.0


def _quantise(price: float, tick: float, mode) -> float:
    """Snap a price to the product tick, biased towards an earlier exit."""

    if tick <= 0:
        return round(price, 8)

    value = Decimal(str(price))
    step = Decimal(str(tick))
    steps = (value / step).to_integral_value(rounding=mode)
    return float(steps * step)
