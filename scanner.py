"""Hourly scanner: alerts on SMC signals from the bar that just closed.
Run:  python scanner.py            (real data + Telegram)
      python scanner.py --test     (sends a test Telegram message)
"""
import json, os, sys
import pandas as pd
import data, notifier, smc_engine, journal

SYMBOL = os.environ.get("SYMBOL", "XAUUSD")
INTERVAL = "1h"
HERE = os.path.dirname(os.path.abspath(__file__))


def params():
    p = {"swing_len": 10, "rr": 2.0, "sl_buf": 0.3}
    f = os.path.join(HERE, "best_params.json")   # written by quant_desk.py
    if os.path.exists(f):
        p.update(json.load(open(f)).get("params", {}))
    return p


def main():
    if "--test" in sys.argv:
        return notifier.send("✅ SMC bot connected. You will get HEADS UP / SIGNAL alerts here.")
    p = params()
    df = data.fetch(SYMBOL, INTERVAL, bars=1500)
    res = smc_engine.run(df, swing_len=p["swing_len"], rr=p["rr"], sl_buf=p["sl_buf"])
    now = pd.Timestamp.now(tz="UTC")
    fresh = [s for s in res.signals if now - s.timestamp <= pd.Timedelta(minutes=130)]
    j = journal.load()
    new = journal.add_signals(j, SYMBOL, "H1", fresh)          # only never-seen signals
    closed = journal.resolve(j, df)                             # score earlier signals vs. price
    journal.save(j)
    print(f"{SYMBOL} last bar {df['timestamp'].iloc[-1]} | params {p} | new signals: {len(new)} | closed: {len(closed)}")
    for s in new:
        notifier.send(notifier.fmt_signal(s, SYMBOL, "H1"))
    for e in closed:
        if e["stage"] == "SIGNAL":
            tag = {"win": "✅ TP HIT", "loss": "❌ SL HIT", "expired": "⏱ CLOSED (time limit)"}[e["status"]]
            notifier.send(f"{tag} - {e['symbol']} {e['kind']}\nEntry {e['entry']} -> result {e['r']:+.2f}R (net of costs)")


if __name__ == "__main__":
    main()
