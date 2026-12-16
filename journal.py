"""Forward-test journal: logs every alert and scores it automatically against TP/SL.
Stored in docs/journal.json (committed by the workflow) so the dashboard can show it.
R = profit in multiples of the risk (1R = distance entry->SL), net of spread + commission.
"""
import json, os
import pandas as pd
import symbols

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, "docs", "journal.json")
EXPIRE_BARS = 120                      # close at market after this many bars if neither level hit


def load():
    try:
        return json.load(open(PATH))
    except Exception:
        return {"entries": []}


def save(j):
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    json.dump(j, open(PATH, "w"), separators=(",", ":"))


def sid(symbol, tf, s):
    return f"{symbol}|{tf}|{int(pd.Timestamp(s.timestamp).timestamp())}|{s.kind}|{s.stage}"


def add_signals(j, symbol, tf, signals, scorer=None):
    """Adds signals not logged before; returns only the NEW ones."""
    have = {e["id"] for e in j["entries"]}
    new = []
    for s in signals:
        i = sid(symbol, tf, s)
        if i in have:
            continue
        j["entries"].append({"id": i, "symbol": symbol, "tf": tf, "t": int(pd.Timestamp(s.timestamp).timestamp()),
                             "kind": s.kind, "stage": s.stage, "entry": s.entry, "sl": s.sl, "tp": s.tp,
                             "rr": s.rr, "status": "open", "r": None, "closed_t": None}
                         | (scorer(s) if scorer else {}))
        new.append(s)
    return new


def _net_r(e, exit_price):
    risk = abs(e["entry"] - e["sl"])
    gross = (exit_price - e["entry"]) if e["kind"] == "LONG" else (e["entry"] - exit_price)
    return round((gross - symbols.cost(e["symbol"])) / risk, 3)


def resolve(j, df, symbol=None):
    """Walks bars after each open entry. Same-bar TP and SL counts as a loss (conservative)."""
    closed = []
    ts = df["timestamp"]
    for e in j["entries"]:
        if e["status"] != "open" or (symbol and e["symbol"] != symbol):
            continue
        after = df[ts > pd.Timestamp(e["t"], unit="s", tz="UTC")]
        for n, (_, b) in enumerate(after.iterrows(), 1):
            long = e["kind"] == "LONG"
            hit_sl = b["low"] <= e["sl"] if long else b["high"] >= e["sl"]
            hit_tp = b["high"] >= e["tp"] if long else b["low"] <= e["tp"]
            if hit_sl:
                e.update(status="loss", r=float(_net_r(e, e["sl"])))
            elif hit_tp:
                e.update(status="win", r=float(_net_r(e, e["tp"])))
            elif n >= EXPIRE_BARS:
                e.update(status="expired", r=float(_net_r(e, float(b["close"]))))
            else:
                continue
            e["closed_t"] = int(b["timestamp"].timestamp())
            closed.append(e)
            break
    return closed


def stats(entries, stage="SIGNAL"):
    done = [e for e in entries if e["stage"] == stage and e["status"] in ("win", "loss", "expired")]
    rs = [e["r"] for e in done]
    wins = [r for r in rs if r > 0]
    loss = [-r for r in rs if r <= 0]
    return {"closed": len(done), "wins": len(wins), "total_r": round(sum(rs), 2),
            "win_rate": round(100 * len(wins) / len(done), 1) if done else None,
            "pf": round(sum(wins) / sum(loss), 2) if loss and sum(loss) > 0 else None}
