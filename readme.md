make it differnet timeframe wise
consider sudden trend reversals/accelerations
store the success rate of the chart patterns
I think we should take multiple range of past sessions like last 2 weeks, last one month and last 3/6 month, to get more accurate results for now.......

## Daily Telegram alert without the laptop

`.github/workflows/daily-alert.yml` runs `daily_alert.py` on GitHub's
servers, so nothing runs on this PC and the laptop can be off.
`run_daily_alert.bat` and the Windows Task Scheduler entry stay as a manual
fallback.

The first attempt is at 15:30 IST, just after the NSE close. GitHub's
scheduler is best effort and silently drops or delays individual triggers, so
the digest is attempted every 15 minutes until 18:00 IST and once more at
18:30 IST. The script is idempotent — it skips instantly when today's session
is already in `alert_state.json` — so the extra slots are cheap and a dropped
trigger is simply picked up by the next one. The 18:30 slot also runs the
watchdog: if the session closed and no digest exists, it messages the chat and
files an issue instead of letting the day pass silently.

The digest is built on the daily candle: the setups that formed on it, the
daily trend and indicators, a three-factor macro read (India VIX, USD/INR,
Brent), the weekly/monthly bias and a sector pulse (which NIFTY sectors are
leading or lagging, with 1-day and 1-month performance), with one line saying
whether the backdrop agrees with the shape. A hammer or hanging man needs the
next session's open to confirm, so at 15:30 it is reported as "awaits next
open" rather than dropped.

One-time setup (all in a browser, no extra tools):

1. Create an empty repository on GitHub (no README, no .gitignore).
2. Point this project at it and push. This project's branch is `master`, so
   publish it as the repository's default branch `main`; scheduled workflows
   only run from the default branch:

   ```
   git remote add github https://github.com/<your-user>/<repo>.git
   git push -u github master:main
   ```

   If `github` already exists from an earlier attempt, fix its address with
   `git remote set-url github https://github.com/<your-user>/<repo>.git`.

3. Repository **Settings -> Secrets and variables -> Actions -> New repository
   secret** and add both:
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_CHAT_ID`

4. Open the **Actions** tab, allow workflows if asked, select *Daily NIFTY
   alert* and press **Run workflow** to send a test digest today.
5. Once that works, disable the local task so you do not get two alerts:

   ```
   Disable-ScheduledTask -TaskName "NIFTY Daily Telegram Alert"
   ```

Notes:

- GitHub runs cron on UTC and can start late or skip a trigger outright; the
  job uses the latest completed session, skips one it already sent, and the
  18:30 IST slot tells you when a whole day was missed.
- To check the pipeline by hand without waiting for the close, run the
  workflow with *Also run the missed-digest check* ticked.
- `alert_state.json` (which session was sent) is committed back by the job
  with the built-in token. That commit also stops GitHub pausing the schedule
  after 60 days of repository inactivity.
- A private repository uses a few Actions minutes per run (2,000 free per
  month); a public repository is unmetered.
- Logs are attached to each run as the `daily-alert-log` artifact.

## Telegram trading group -> Delta Exchange

`trade_sync/` reads a private Telegram group, parses each trade call into a
symbol, side, entry, stop and targets, and places the matching order on Delta
Exchange within about a second. It is a dry run until `--live` (or
`TRADE_EXECUTE=true`), refuses calls without a stop, checks that the stop and
targets are on the correct side of the entry, sizes from the account balance and
the stop distance, and logs every decision to `logs/trade_sync.jsonl`.

Setup, message formats and limits are in `trade_sync/README.md`; offline tests
are `venv\Scripts\python.exe test_trade_sync.py`.
