"""Configuration for the Telegram -> Delta agent, all from the environment.

Copy the block from .env.example into .env and fill it in. Nothing here has a
secret default: without keys the agent stays in dry-run and only parses.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from alerts.telegram import load_env

ROOT = Path(__file__).resolve().parent.parent

DEFAULT_SYMBOL_MAP: dict[str, str] = {}


def _text(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _float(name: str, default: float) -> float:
    raw = _text(name)
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _int(name: str, default: int) -> int:
    return int(_float(name, float(default)))


def _bool(name: str, default: bool) -> bool:
    raw = _text(name).lower()
    if not raw:
        return default
    return raw in ("1", "true", "yes", "y", "on")


def _symbol_map() -> dict[str, str]:
    raw = _text("SYMBOL_MAP")
    mapping: dict[str, str] = {}

    for chunk in raw.replace(";", ",").split(","):
        if "=" not in chunk:
            continue
        base, product = (part.strip() for part in chunk.split("=", 1))
        if base and product:
            mapping[base.upper()] = product.upper()

    return mapping


@dataclass
class Settings:
    # Delta Exchange
    api_key: str = ""
    api_secret: str = ""
    environment: str = "india"
    base_url: str = ""
    margin_asset: str = ""

    # Telegram
    telegram_mode: str = "user"          # "user" (Telethon) or "bot"
    api_id: int = 0
    api_hash: str = ""
    group: str = ""
    session_path: Path = ROOT / "trade_sync" / "telegram"
    bot_token: str = ""
    allowed_senders: set[str] = field(default_factory=set)
    ignore_bots: bool = True

    # Execution
    execute: bool = False
    require_stop: bool = True
    entry_order_type: str = "market"
    max_slippage_pct: float = 1.5
    min_confidence: float = 0.6
    paper_balance: float = 10_000.0

    # Risk
    risk_pct: float = 1.0
    margin_pct: float = 10.0
    leverage: float = 5.0
    max_notional: float = 0.0
    max_contracts: float = 0.0
    max_open_positions: int = 3
    max_signals_per_hour: int = 10
    hedge: bool = False

    # Signals
    symbol_map: dict[str, str] = field(default_factory=dict)
    default_suffix: str = "USD"
    duplicate_window_min: float = 15.0

    # Notifications (optional, reuses the daily-alert bot)
    alert_bot_token: str = ""
    alert_chat_id: str = ""

    # Files
    state_path: Path = ROOT / "trade_sync_state.json"
    journal_path: Path = ROOT / "logs" / "trade_sync.jsonl"
    log_file: Path = ROOT / "logs" / "trade_sync.log"
    bot_offset_path: Path = ROOT / "trade_sync_bot_offset.txt"

    @property
    def live(self) -> bool:
        return self.execute

    def problems(self) -> list[str]:
        """Everything that stops the agent from running as configured."""

        issues: list[str] = []

        if self.execute:
            if not self.api_key or not self.api_secret:
                issues.append(
                    "TRADE_EXECUTE is on but DELTA_API_KEY / DELTA_API_SECRET are empty"
                )
            if self.risk_pct <= 0 and self.margin_pct <= 0:
                issues.append("both RISK_PER_TRADE_PCT and MARGIN_PER_TRADE_PCT are 0")

        if self.telegram_mode == "user":
            if not self.api_id or not self.api_hash:
                issues.append("TELEGRAM_API_ID / TELEGRAM_API_HASH are required for user mode")
        elif self.telegram_mode == "bot":
            if not self.bot_token:
                issues.append("TELEGRAM_BOT_TOKEN is required for bot mode")
        else:
            issues.append("TELEGRAM_MODE must be 'user' or 'bot'")

        if not self.group:
            issues.append("TELEGRAM_GROUP is not set")

        return issues


def load_settings(env_file: Path | str | None = ROOT / ".env", live: bool = False) -> Settings:
    if env_file:
        load_env(env_file)

    return Settings(
        api_key=_text("DELTA_API_KEY"),
        api_secret=_text("DELTA_API_SECRET"),
        environment=_text("DELTA_ENV", "india") or "india",
        base_url=_text("DELTA_BASE_URL"),
        margin_asset=_text("MARGIN_ASSET"),
        telegram_mode=_text("TELEGRAM_MODE", "user").lower() or "user",
        api_id=_int("TELEGRAM_API_ID", 0),
        api_hash=_text("TELEGRAM_API_HASH"),
        group=_text("TELEGRAM_GROUP"),
        session_path=Path(_text("TELEGRAM_SESSION") or ROOT / "trade_sync" / "telegram"),
        bot_token=_text("TELEGRAM_BOT_TOKEN"),
        allowed_senders={
            part.strip()
            for part in _text("ALLOWED_SENDERS").replace(";", ",").split(",")
            if part.strip()
        },
        ignore_bots=_bool("IGNORE_BOTS", True),
        execute=bool(live or _bool("TRADE_EXECUTE", False)),
        require_stop=_bool("REQUIRE_STOP", True),
        entry_order_type=_text("ENTRY_ORDER_TYPE", "market").lower() or "market",
        max_slippage_pct=_float("MAX_SLIPPAGE_PCT", 1.5),
        min_confidence=_float("MIN_SIGNAL_CONFIDENCE", 0.6),
        paper_balance=_float("PAPER_BALANCE", 10_000.0),
        risk_pct=_float("RISK_PER_TRADE_PCT", 1.0),
        margin_pct=_float("MARGIN_PER_TRADE_PCT", 10.0),
        leverage=_float("LEVERAGE", 5.0),
        max_notional=_float("MAX_NOTIONAL", 0.0),
        max_contracts=_float("MAX_CONTRACTS", 0.0),
        max_open_positions=_int("MAX_OPEN_POSITIONS", 3),
        max_signals_per_hour=_int("MAX_SIGNALS_PER_HOUR", 10),
        hedge=_bool("ALLOW_HEDGE", False),
        symbol_map=_symbol_map(),
        default_suffix=_text("SYMBOL_SUFFIX", "USD") or "USD",
        duplicate_window_min=_float("DUPLICATE_WINDOW_MIN", 15.0),
        alert_bot_token=_text("ALERT_BOT_TOKEN") or _text("TELEGRAM_BOT_TOKEN"),
        alert_chat_id=_text("ALERT_CHAT_ID") or _text("TELEGRAM_CHAT_ID"),
    )
