# SMC Alert Bot (alerts only - no trading)

Scans XAUUSD H1 every hour with your SMC logic (CHoCH -> HEADS UP, CHoCH + FVG -> SIGNAL)
and sends entry / SL / TP to your Telegram. Runs free in the cloud - laptop can be off.
A weekly "Quant Desk" job tests parameter variants on data they were not tuned on and
updates the scanner's settings only if a variant survives.

## 1. Telegram (3 min)
1. In Telegram open @BotFather -> /newbot -> copy the TOKEN.
2. Open your new bot, press Start, send "hi".
3. Visit https://api.telegram.org/bot<TOKEN>/getUpdates -> copy `"chat":{"id": NUMBER`.

## 1b. ntfy instead of (or as well as) Telegram - free phone notifications
Install the "ntfy" app (Play Store), tap + and subscribe to a long random topic name you invent,
e.g. `smc-gold-k39dj28xq7`. Anyone who knows the name can read it, so make it hard to guess.
Add that name as the GitHub secret `NTFY_TOPIC`. You can use ntfy, Telegram, or both.

## 2. GitHub (free, no card)
1. Create an account at github.com -> New repository (private is fine) -> upload ALL files
   from this folder, including the hidden `.github` folder (easiest: drag the unzipped folder
   into the "uploading an existing file" page).
2. Repo -> Settings -> Secrets and variables -> Actions -> New secret:
   `TELEGRAM_TOKEN` and `TELEGRAM_CHAT_ID`.
3. Actions tab -> enable workflows -> "SMC scanner" -> Run workflow. Check the log, then
   run "Quant desk" once the same way.
To test Telegram only: run `python scanner.py --test` locally with the two env vars set.

## 3. Your own live dashboard (free, phone-friendly)
Repo -> Settings -> Pages -> Source: "Deploy from a branch" -> Branch `main`, folder `/docs` -> Save.
After a minute your dashboard is at `https://<your-username>.github.io/<repo-name>/`.
Open it on your phone and use "Add to Home screen". It shows candlesticks with order blocks, FVGs,
BOS/CHoCH, HEADS UP / SIGNAL markers and TP/SL boxes on M15 / H1 / H4 / D1, plus backtest stats.
The data refreshes each hour when the scanner runs (the page is not tick-by-tick live).
Private repos need a paid GitHub plan for Pages - keep the repo public (it holds no secrets).

## Why GitHub and not PythonAnywhere?
New free PythonAnywhere accounts only get (at most) one DAILY scheduled task and no always-on
tasks, and have a restricted outbound whitelist - not enough for hourly scans.
GitHub Actions can run hourly for free. Note GitHub cron can start a few minutes late.

## Later: live trading on a VPS
Add an `executor.py` using the MetaTrader5 Python package (Windows VPS only) that reads the
same signals. Not included yet by design.

## Honest limits
- Alerts are for SMC setups from your indicator logic, not guaranteed profits.
- Yahoo gold futures (GC=F) prices differ slightly from Exness XAUUSD; always check your chart.
- The Quant Desk tests 24 variants; some will look good by luck. Only trust a variant that
  stays good over weeks of live alerts.
