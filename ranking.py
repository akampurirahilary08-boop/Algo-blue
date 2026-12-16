"""Quality rating (0-100) for a fresh signal, so simultaneous alerts can be ranked.
  40 pts  higher-timeframe confluence (score 0-3, see confluence.py)
  40 pts  track record of that strategy on that market in your own journal (needs 10+ closed trades;
          until then it counts as neutral and is labelled 'unproven')
  20 pts  reward-to-risk (3R or more = full marks)
This is a ranking heuristic, NOT a win probability."""

MIN_TRADES = 10


def track(j, symbol, tf):
    done = [e for e in j.get("entries", []) if e["stage"] == "SIGNAL" and e["status"] != "open"
            and e["tf"] == tf and e["symbol"] == symbol]
    if len(done) < MIN_TRADES:                       # fall back to the strategy across all markets
        done = [e for e in j.get("entries", []) if e["stage"] == "SIGNAL" and e["status"] != "open" and e["tf"] == tf]
    if len(done) < MIN_TRADES:
        return None, len(done)
    return sum(e["r"] for e in done) / len(done), len(done)


def rate(j, symbol, tf, sig, conf):
    avg, n = track(j, symbol, tf)
    t = 0.5 if avg is None else max(0.0, min(1.0, (avg + 0.5) / 1.5))
    q = round(40 * conf["score"] / 3 + 40 * t + 20 * min(sig.rr / 3, 1))
    note = "unproven strategy" if avg is None else f"track record {avg:+.2f}R over {n} trades"
    return {"q": q, "grade": "A" if q >= 75 else "B" if q >= 55 else "C", "note": note}
