"""Hourly scanner for every enabled market (see symbols.py): alerts on SMC signals from the bar that
just closed, logs them in the forward journal and scores earlier ones.
Run:  python scanner.py            (real data + Telegram/ntfy)
      python scanner.py --test     (sends a test message)
"""
import glob, importlib.util, json, os, sys
import pandas as pd
import confluence, ranking, data, notifier, smc_engine, journal, symbols

INTERVAL = "1h"
HERE = os.path.dirname(os.path.abspath(__file__))


def params(symbol):
    p = {"swing_len": 10, "rr": 2.0, "sl_buf": 0.3}
    f = os.path.join(HERE, "best_params.json")        # written by quant_desk.py, one entry per symbol
    if os.path.exists(f):
        try:
            j = json.load(open(f))
            if isinstance(j.get(symbol), dict):
                p.update(j[symbol])
            elif symbol == "XAUUSD" and isinstance(j.get("params"), dict):   # older single-symbol format
                p.update(j["params"])
        except Exception:
            pass
    return p


def run_plugins(df, symbol):
    """Runs every enabled strategies/*.py for this symbol (module attribute SYMBOLS, default ["XAUUSD"])."""
    out = []
    for f in sorted(glob.glob(os.path.join(HERE, "strategies", "*.py"))):
        name = os.path.splitext(os.path.basename(f))[0]
        try:
            spec = importlib.util.spec_from_file_location(name, f)
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            if not getattr(m, "ENABLED", False) or symbol not in getattr(m, "SYMBOLS", ["XAUUSD"]):
                continue
            label = getattr(m, "NAME", name)
            nd = symbols.cfg(symbol)["dec"]
            for d in m.signals(df.copy()):
                i = int(d["index"])
                entry = float(d.get("entry", df["close"].iloc[i]))
                sl, tp = float(d["sl"]), float(d["tp"])
                kind = "LONG" if str(d["kind"]).upper() in ("BUY", "LONG") else "SHORT"
                if not ((sl < entry < tp) if kind == "LONG" else (tp < entry < sl)):
                    continue
                rr = round(abs(tp - entry) / abs(entry - sl), 2)
                out.append((label, smc_engine.Signal(index=i, timestamp=df["timestamp"].iloc[i], kind=kind,
                            stage="SIGNAL", entry=round(entry, nd), sl=round(sl, nd), tp=round(tp, nd), rr=rr, atr=0.0)))
        except Exception as e:
            print(f"[plugin {name}] skipped: {e}")
    return out


PENDING = []          # new alerts of this run, sent together at the end so they can be ranked


def flush(j):
    items = []
    for symbol, tf, shown, s, cf, dec in PENDING:
        items.append((ranking.rate(j, symbol, tf, s, cf), symbol, shown, s, cf, dec))
    items.sort(key=lambda x: -x[0]["q"])
    for r, symbol, shown, s, cf, dec in items:
        notifier.send(notifier.fmt_signal(s, symbol, shown, dec, cf, r))
    if len(items) >= 2:
        lines = [f"{i}. {x[1]} {'BUY' if x[3].kind == 'LONG' else 'SELL'} ({x[2]}) - quality {x[0]['q']}/100 {x[0]['grade']}" for i, x in enumerate(items, 1)]
        notifier.send("🏆 Ranked signals this hour (best first)\n" + "\n".join(lines) +
                      f"\nTop pick: {items[0][1]} ({items[0][0]['note']}, {items[0][4]['why']}).\nRanking is a guide, not a win probability.")
    PENDING.clear()


def scan_symbol(symbol, j, now):
    dec = symbols.cfg(symbol)["dec"]
    p = params(symbol)
    df = data.fetch(symbol, INTERVAL, bars=1500)
    res = smc_engine.run(df, swing_len=p["swing_len"], rr=p["rr"], sl_buf=p["sl_buf"], nd=dec)
    fresh = [s for s in res.signals if now - s.timestamp <= pd.Timedelta(minutes=130)]
    sc = lambda s: confluence.score(df, s.kind, s.timestamp)
    min_score = int(os.environ.get("SMC_MIN_SCORE", "0"))       # e.g. 2 = alert only when H4/D1/zone agree (all are still journaled)
    new = journal.add_signals(j, symbol, "H1", fresh, sc)       # only never-seen signals
    closed = journal.resolve(j, df, symbol)                     # score earlier signals vs. price
    print(f"{symbol}: last bar {df['timestamp'].iloc[-1]} | params {p} | new: {len(new)} | closed: {len(closed)}")
    for s in new:
        cf = sc(s)
        if cf["score"] >= min_score:
            PENDING.append((symbol, "H1", "H1", s, cf, dec))
    for e in closed:
        if e["stage"] == "SIGNAL":
            tag = {"win": "✅ TP HIT", "loss": "❌ SL HIT", "expired": "⏱ CLOSED (time limit)"}[e["status"]]
            notifier.send(f"{tag} - {e['symbol']} {e['kind']}\nEntry {e['entry']} -> result {e['r']:+.2f}R (net of costs)")
    for label, sg in run_plugins(df, symbol):
        if now - sg.timestamp <= pd.Timedelta(minutes=130):
            if journal.add_signals(j, symbol, f"H1:{label}", [sg], sc):
                cf = sc(sg)
                if cf["score"] >= min_score:
                    PENDING.append((symbol, f"H1:{label}", f"H1 - {label}", sg, cf, dec))


def heartbeat(j, now, failed):
    """One 'I'm alive' message a day (~09:00 Kampala) so silence never means 'maybe broken'."""
    if now.hour != 6 or os.environ.get("SMC_NO_HEARTBEAT"):
        return
    syms = symbols.enabled()
    day = now.strftime("%Y-%m-%d")
    ents = [e for e in j.get("entries", []) if e.get("t", 0) >= now.timestamp() - 86400]
    msg = f"💓 SMC bot alive {day}: scanned {len(syms) - len(failed)}/{len(syms)} markets, {len(ents)} alerts in the last 24h."
    if failed:
        msg += " ⚠️ Failed: " + ", ".join(failed)
    try:
        notifier.send(msg)
    except Exception as e:
        print("heartbeat failed:", e)


def main():
    if "--test" in sys.argv:
        return notifier.send("✅ SMC bot connected. You will get HEADS UP / SIGNAL alerts here.")
    now = pd.Timestamp.now(tz="UTC")
    j = journal.load()
    failed = []
    for symbol in symbols.enabled():
        try:
            scan_symbol(symbol, j, now)
        except Exception as e:                                  # one broken market must not stop the others
            print(f"{symbol}: FAILED - {e}")
            failed.append(symbol)
    journal.save(j)
    flush(j)
    heartbeat(j, now, failed)
    if failed and len(failed) == len(symbols.enabled()):
        sys.exit(1)


if __name__ == "__main__":
    main()
