"""Telegram trade calls -> Delta Exchange orders.

The agent reads a private Telegram group, turns each call into a structured
signal (symbol, side, entry, stop, targets) and places the matching order on
Delta Exchange within a second or two of the message arriving.

Modules:
    config    environment-driven settings
    signals   free-text message -> Signal
    delta     Delta Exchange REST client (v2)
    sizing    risk-based contract sizing and validation
    executor  Signal -> orders, with dry-run, dedupe and a trade journal
    listener  Telethon user client or bot long-polling for the group
"""

__all__ = ["config", "signals", "delta", "sizing", "executor", "listener"]
