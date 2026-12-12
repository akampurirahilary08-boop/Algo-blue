"""Builds docs/data.json for the dashboard: candles + SMC overlays + signals + backtest
stats for several timeframes, all resampled from ONE base feed so they stay in sync.
Run:  python export_dashboard.py
"""
import json, os
import numpy as np
import pandas as pd
import data, smc_engine, backtest_engine, scanner

SYMBOL = os.environ.get("SYMBOL", "XAUUSD")
HERE = os.path.dirname(os.path.abspath(__file__))
SHOW = 300                                   # candles shown per timeframe
TFS = {"M15": "15min", "H1": "1h", "H4": "4h", "D1": "1D"}


def resample(base, rule, step):
    d = base.set_index("timestamp").resample(rule).agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}).dropna()
    d = d.reset_index()
    end = d["timestamp"].iloc[-1] + pd.Timedelta(rule if rule[0].isdigit() and "D" not in rule else "1D" if "D" in rule else rule)
    if end > base["timestamp"].iloc[-1] + step:     # last bucket still forming -> drop
        d = d.iloc[:-1]
    return d.reset_index(drop=True)


def pivot_index(df, i, price, up):
    col = "high" if up else "low"
    for k in range(i - 1, max(i - 80, -1), -1):
        if abs(df[col].iloc[k] - price) < 1e-9:
            return k
    return max(i - 10, 0)


def build(df, p, tf):
    res = smc_engine.run(df, swing_len=p["swing_len"], rr=p["rr"], sl_buf=p["sl_buf"])
    n, off = len(df), max(len(df) - SHOW, 0)
    T = lambda i: int(df["timestamp"].iloc[min(i, n - 1)].timestamp())
    inwin = lambda i: i >= off
    candles = [[T(i), round(float(r.open), 2), round(float(r.high), 2), round(float(r.low), 2),
                round(float(r.close), 2)] for i, r in enumerate(df.iloc[off:].itertuples(), off)]
    cl = df["close"].values

    def mitigated(start, lo, hi, bull):
        """First bar after the zone where price closes through it (zone then stops)."""
        for k in range(start + 3, n):
            if (bull and cl[k] < lo) or (not bull and cl[k] > hi):
                return k
        return n - 1

    ob, fvg = [], []
    for o in res.order_blocks:
        bull = o.kind in ("demand", "breaker_dem")
        end = min(mitigated(o.start_idx, o.low, o.high, bull), o.end_idx + 40, n - 1)
        if end >= off:
            ob.append({"a": o.start_idx - off, "b": end - off, "hi": o.high, "lo": o.low, "k": o.kind, "hp": bool(o.high_prob)})
    for f in res.fvgs:
        end = min(mitigated(f.start_idx, f.bot, f.top, f.kind == "bull"), f.end_idx + 20, n - 1)
        if end >= off:
            fvg.append({"a": f.start_idx - off, "b": end - off, "top": f.top, "bot": f.bot, "k": f.kind})
    bos = []
    for b in res.bos_events:
        if inwin(b["index"]):
            up = b["kind"].endswith("up")
            bos.append({"a": max(pivot_index(df, b["index"], b["price"], up), off) - off,
                        "b": b["index"] - off, "p": round(b["price"], 2), "k": b["kind"]})
    sig = [{"i": s.index - off, "t": T(s.index), "k": s.kind, "st": s.stage, "e": s.entry, "sl": s.sl,
            "tp": s.tp} for s in res.signals if inwin(s.index)]
    bt = backtest_engine.run(res, symbol=SYMBOL, signal_only=True)
    eq = bt.equity_curve
    if len(eq) > 120:
        eq = [eq[int(j)] for j in np.linspace(0, len(eq) - 1, 120)]
    stats = {"trades": bt.total_trades, "win_rate": bt.win_rate, "pf": None if bt.profit_factor == float("inf") else bt.profit_factor,
             "max_dd": bt.max_drawdown, "ret": bt.return_pct, "avg_rr": bt.avg_rr}
    return {"candles": candles, "ob": ob, "fvg": fvg, "bos": bos, "sig": sig, "stats": stats, "equity": eq}


def main():
    p = scanner.params()
    base = data.fetch(SYMBOL, "15m")
    hourly = data.fetch(SYMBOL, "1h")
    out = {"symbol": SYMBOL, "updated": pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%d %H:%M UTC"),
           "updated_ts": int(pd.Timestamp.now(tz="UTC").timestamp()),
           "params": p, "tf": {}}
    step = pd.Timedelta(minutes=15)
    for tf, rule in TFS.items():
        if tf == "D1":      # 15m feed only spans ~60 days, so use the longer hourly feed for D1
            df = resample(hourly, rule, pd.Timedelta(hours=1))
        else:
            df = base if tf == "M15" else resample(base, rule, step)
        out["tf"][tf] = build(df, p, tf)
        print(tf, len(df), "bars,", len(out["tf"][tf]["sig"]), "signals in view")
    os.makedirs(os.path.join(HERE, "docs"), exist_ok=True)
    json.dump(out, open(os.path.join(HERE, "docs", "data.json"), "w"), separators=(",", ":"))


if __name__ == "__main__":
    main()
