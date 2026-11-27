# Telegram group -> Delta Exchange

Reads a private Telegram group where trades are called out, turns each message
into a structured signal, and places the matching order on Delta Exchange in
well under a second after the message arrives.

```
group message ──▶ parser ──▶ risk checks ──▶ Delta REST ──▶ journal + alert
                    │            │
                    │            └─ size from your balance and the stop
                    └─ symbol, side, entry, SL, targets
```

## What it will and will not do

- **Reads** the group as your own Telegram account (Telethon user session), so a
  private group you are already in needs no bot admin rights. A bot mode is
  included as an alternative.
- **Only acts on messages that look like a call**: a symbol plus long/short
  (or buy/sell). "BTC looking weak" is ignored.
- **Refuses** a call with no stop loss (by default), a stop or target on the
  wrong side of the entry, or a price that has already run past
  `MAX_SLIPPAGE_PCT` from the stated entry.
- **Never opens a second position** on a product it already holds unless
  `ALLOW_HEDGE=true`.
- **Is a dry run until you say otherwise.** Nothing is placed without
  `--live` or `TRADE_EXECUTE=true`.
- **Does not read images or charts.** If your group posts calls as screenshots,
  the text caption is what gets parsed.
- **Does not scale out.** The first target becomes one reduce-only TP order; the
  other targets are recorded in the journal for you to manage.

## 1. Telegram credentials

### User mode (recommended for a private group)

1. Open <https://my.telegram.org> -> *API development tools*, create an app.
   Copy the `api_id` (a number) and `api_hash`.
2. Put them in `.env` as `TELEGRAM_API_ID` / `TELEGRAM_API_HASH`, and set
   `TELEGRAM_GROUP` to the group's id (`-100...`), `@username`, or invite link
   (`https://t.me/+...`, which it will join once).
3. The first run asks for your phone number, the login code Telegram sends, and
   your 2FA password if you have one. It then writes
   `trade_sync/telegram.session`, which is git-ignored. Keep that file private:
   it is a logged-in session.
4. Use a Telegram account you are comfortable automating. Telegram may flag
   accounts that behave like bots; this agent only reads.

Find a group id: open the group in Telegram Web, the URL ends with the id; or
forward any group message to `@userinfobot`.

### Bot mode (alternative)

1. Create a bot with `@BotFather`, add it to the group.
2. In BotFather: `/setprivacy` -> *Disable*, then remove and re-add the bot to
   the group (or make it an admin). **Without this a bot only sees commands,
   not trade calls.**
3. Set `TELEGRAM_MODE=bot`, `TELEGRAM_BOT_TOKEN=...`, and `TELEGRAM_GROUP=-100...`.

Bot mode uses `getUpdates` long-polling, so only one process may poll the token
at a time. If your daily NIFTY alert uses the same bot, that is fine; it only
sends.

## 2. Delta Exchange keys

1. Delta -> *API Keys* -> create a key with **Trading** permission.
2. **Whitelist this machine's public IP** if the account offers it. Requests
   come from your computer, not from a server.
3. Start on testnet: set `DELTA_ENV=india-testnet` or `global-testnet`, create
   keys on the matching testnet site, and trade there first.
4. India and Global are separate accounts: keys, product ids and balances do not
   carry across. `DELTA_ENV` picks one:

   | `DELTA_ENV`      | Base URL                            |
   |------------------|-------------------------------------|
   | `india`          | `https://api.india.delta.exchange`  |
   | `india-testnet`  | `https://cdn-ind.testnet.deltaex.org` |
   | `global`         | `https://api.delta.exchange`        |
   | `global-testnet` | `https://testnet-api.delta.exchange`|

The signature is valid for five seconds, so the client measures the offset
between your clock and Delta's and corrects for it. Keep Windows time synced.

## 3. Configuration

Copy the trade block from `.env.example` into `.env`. The ones that matter:

| Variable | Default | Meaning |
|----------|---------|---------|
| `TRADE_EXECUTE` | `false` | `true` places real orders (same as `--live`) |
| `RISK_PER_TRADE_PCT` | `1.0` | % of balance risked between entry and stop |
| `MARGIN_PER_TRADE_PCT` | `10.0` | margin per trade when the call has no stop |
| `LEVERAGE` | `5` | used for margin sizing and the margin estimate |
| `MAX_NOTIONAL` | `0` | hard cap per order in quote currency, 0 = off |
| `MAX_CONTRACTS` | `0` | hard cap on contracts per order, 0 = off |
| `MAX_OPEN_POSITIONS` | `3` | refuse new entries beyond this |
| `MAX_SIGNALS_PER_HOUR` | `10` | flood protection |
| `REQUIRE_STOP` | `true` | refuse calls without a stop loss |
| `MAX_SLIPPAGE_PCT` | `1.5` | skip a call whose price has already moved |
| `ENTRY_ORDER_TYPE` | `market` | `market` for instant fills, `limit` at the stated entry |
| `MIN_SIGNAL_CONFIDENCE` | `0.6` | parser confidence needed to act |
| `ALLOW_HEDGE` | `false` | allow a second position on the same product |
| `PAPER_BALANCE` | `10000` | paper balance used in dry runs |
| `ALLOWED_SENDERS` | empty | comma-separated ids/usernames to trust; empty = anyone |
| `SYMBOL_MAP` | empty | `PEPE=1000PEPEUSD` style product overrides |

Sizing is contract-aware: it reads `contract_value`, `contract_unit_currency`
and `tick_size` from Delta's product, so a 0.001 BTC contract, a 0.01 ETH
contract and a 1 SOL contract all size correctly (sizes are whole contracts).
With a stop, size = risk budget / risk per contract; without one,
size = (margin budget x leverage) / contract notional.

## 4. Commands

```bat
REM verify keys, clock, products, balance, open positions
venv\Scripts\python.exe -m trade_sync.main --check

REM parse one call and show what would happen (no orders)
venv\Scripts\python.exe -m trade_sync.main --message "BTCUSD long entry 68000 sl 67500 tp 69000"

REM try a whole file of calls, one per line
venv\Scripts\python.exe -m trade_sync.main --file calls.txt

REM listen to the group (dry run)
venv\Scripts\python.exe -m trade_sync.main

REM listen and trade for real
venv\Scripts\python.exe -m trade_sync.main --live
```

`run_trade_agent.bat` does the same and passes arguments through. To run it
unattended, point Task Scheduler at it with *Run whether user is logged on or
not* and *Start in* set to this folder.

## 5. What happens on a call

Example: `BTCUSD LONG | Entry: 68,500 | SL 67,800 | TP1 69,200 TP2 70,000`

1. Parse: BTCUSD, buy, entry 68,500, stop 67,800, targets 69,200 / 70,000.
2. Check: stop is below the entry, targets above, price within 1.5% of 68,500,
   no existing BTCUSD position, under the position and hourly caps.
3. Size: 1% of the balance between 68,500 and 67,800, floored to the lot size.
4. Orders, in this order:
   - market buy for the full size;
   - reduce-only stop-market sell at 67,800;
   - reduce-only limit sell at 69,200.
   Exits are placed immediately after the entry, so a flash move is covered.
5. Journal entry in `logs/trade_sync.jsonl`, Telegram alert if
   `ALERT_BOT_TOKEN` / `ALERT_CHAT_ID` are set.

`BTC close all` closes the position at market after cancelling its resting
orders. A close needs no side in the message.

## 6. Message formats that work

```
BTCUSD LONG | Entry: 68,500 | SL 67,800 | TP1 69,200 TP2 70,000
buy eth above 3500, stop loss 3420, target 3600 / 3680
SHORT SOL @ 180-182 sl-186 tgt 174
ETH long entry 3000 sl 1% tp 2%
BTC/USDT Perp
Direction: SHORT
Entry - 68,500
SL - 68,900
TP1 - 68,000
```

Entry ranges are averaged; `k`/`m` suffixes, commas and `₹`/`$` are handled.
A signal with a stop on the wrong side, or a target on the wrong side, is
skipped and journalled with the reason rather than "repaired".

## 7. Tests and troubleshooting

```bat
venv\Scripts\python.exe test_trade_sync.py
```

| Symptom | Cause / fix |
|---------|-------------|
| `signature ... invalid` | clock drift; the client corrects it, but check Windows time sync and that the key belongs to this `DELTA_ENV` |
| `api key ... invalid` | keys from the other environment (India vs Global) |
| `product lookup failed` | wrong `SYMBOL_SUFFIX`/`SYMBOL_MAP`, or the pair is not listed |
| bot sees no calls | BotFather privacy mode is still on, or the bot is not an admin |
| `size below the minimum` | balance too small for one lot at that stop distance |
| `position already open` | intended; set `ALLOW_HEDGE=true` only if you really want both sides |
| `price ... is x% from the stated entry` | the call is stale; raise `MAX_SLIPPAGE_PCT` if you accept that |

Dry runs still fetch the public product and ticker (and use `PAPER_BALANCE` for
sizing), so they show the real contract and a realistic size without keys.

## Risk

This places real orders with your money from messages written by other people.
Calls can be wrong, late, edited after posting, or meant for a different
instrument. Start on testnet, keep `RISK_PER_TRADE_PCT` small, set
`MAX_NOTIONAL`, and watch the journal against the group before trusting it.
Edits and deletions of group messages are ignored: only the message as first
received is acted on.
