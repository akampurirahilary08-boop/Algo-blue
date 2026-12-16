"""Builds the dashboard data: docs/data/<SYMBOL>.json (candles + SMC overlays + signals + backtest stats for
M15/H1/H4/D1, all resampled from ONE base feed so timeframes stay in sync), docs/symbols.json (market list),
and docs/hist/<SYMBOL>.json (long history for the Strategy Lab; refreshed monthly to keep the repo small).
Run:  python export_dashboard.py
"""
import json, os
import numpy as np
import pandas as pd
import data, smc_engine, backtest_engine, scanner, symbols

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


def build(df, p, symbol):
    nd = symbols.cfg(symbol)["dec"]
    res = smc_engine.run(df, swing_len=p["swing_len"], rr=p["rr"], sl_buf=p["sl_buf"], nd=nd)
    n, off = len(df), max(len(df) - SHOW, 0)
    T = lambda i: int(df["timestamp"].iloc[min(i, n - 1)].timestamp())
    R = lambda v: round(float(v), nd)
    candles = [[T(i), R(r.open), R(r.high), R(r.low), R(r.close)] for i, r in enumerate(df.iloc[off:].itertuples(), off)]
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
            ob.append({"a": o.start_idx - off, "b": end - off, "hi": R(o.high), "lo": R(o.low), "k": o.kind, "hp": bool(o.high_prob)})
    for f in res.fvgs:
        end = min(mitigated(f.start_idx, f.bot, f.top, f.kind == "bull"), f.end_idx + 20, n - 1)
        if end >= off:
            fvg.append({"a": f.start_idx - off, "b": end - off, "top": R(f.top), "bot": R(f.bot), "k": f.kind})
    bos = []
    for b in res.bos_events:
        if b["index"] >= off:
            up = b["kind"].endswith("up")
            bos.append({"a": max(pivot_index(df, b["index"], b["price"], up), off) - off,
                        "b": b["index"] - off, "p": R(b["price"]), "k": b["kind"]})
    sig = [{"i": s.index - off, "t": T(s.index), "k": s.kind, "st": s.stage, "e": s.entry, "sl": s.sl,
            "tp": s.tp} for s in res.signals if s.index >= off]
    bt = backtest_engine.run(res, symbol=symbol, signal_only=True)
    eq = bt.equity_curve
    if len(eq) > 120:
        eq = [eq[int(j)] for j in np.linspace(0, len(eq) - 1, 120)]
    stats = {"trades": bt.total_trades, "win_rate": bt.win_rate, "pf": None if bt.profit_factor == float("inf") else bt.profit_factor,
             "max_dd": bt.max_drawdown, "ret": bt.return_pct, "avg_rr": bt.avg_rr}
    return {"candles": candles, "ob": ob, "fvg": fvg, "bos": bos, "sig": sig, "stats": stats, "equity": eq}


def write_hist(symbol, base, hourly):
    nd = symbols.cfg(symbol)["dec"]
    rnd = lambda df: [[int(r.timestamp.timestamp()), round(float(r.open), nd), round(float(r.high), nd),
                       round(float(r.low), nd), round(float(r.close), nd)] for r in df.itertuples()]
    h = {"M15": rnd(base), "H1": rnd(hourly), "H4": rnd(resample(hourly, "4h", pd.Timedelta(hours=1))),
         "D1": rnd(resample(hourly, "1D", pd.Timedelta(hours=1)))}
    os.makedirs(os.path.join(HERE, "docs", "hist"), exist_ok=True)
    json.dump({"symbol": symbol, "tf": h}, open(os.path.join(HERE, "docs", "hist", f"{symbol}.json"), "w"), separators=(",", ":"))


def export_symbol(symbol, now):
    p = scanner.params(symbol)
    base = data.fetch(symbol, "15m")
    hourly = data.fetch(symbol, "1h")
    out = {"symbol": symbol, "updated": now.strftime("%Y-%m-%d %H:%M UTC"), "updated_ts": int(now.timestamp()),
           "params": p, "tf": {}}
    step = pd.Timedelta(minutes=15)
    for tf, rule in TFS.items():
        if tf == "D1":      # the 15m feed only spans ~60 days, so D1 uses the longer hourly feed
            df = resample(hourly, rule, pd.Timedelta(hours=1))
        else:
            df = base if tf == "M15" else resample(base, rule, step)
        out["tf"][tf] = build(df, p, symbol)
    os.makedirs(os.path.join(HERE, "docs", "data"), exist_ok=True)
    json.dump(out, open(os.path.join(HERE, "docs", "data", f"{symbol}.json"), "w"), separators=(",", ":"))
    hp = os.path.join(HERE, "docs", "hist", f"{symbol}.json")
    if not os.path.exists(hp) or (now.day <= 7 and now.weekday() == 0 and now.hour < 3):
        write_hist(symbol, base, hourly)
    print(symbol, "OK", {tf: len(v["candles"]) for tf, v in out["tf"].items()})


def main():
    now = pd.Timestamp.now(tz="UTC")
    done = []
    for s in symbols.enabled():
        try:
            export_symbol(s, now)
            done.append(s)
        except Exception as e:
            print(f"{s}: FAILED - {e}")
    meta = [{"id": s, **{k: v for k, v in symbols.cfg(s).items() if k != "ticker"}} for s in done]
    os.makedirs(os.path.join(HERE, "docs"), exist_ok=True)
    json.dump({"updated": now.strftime("%Y-%m-%d %H:%M UTC"), "symbols": meta},
              open(os.path.join(HERE, "docs", "symbols.json"), "w"), separators=(",", ":"))
    if not done:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
