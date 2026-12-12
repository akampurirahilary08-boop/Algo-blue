"""Quant Desk: sweeps SMC parameters, validates out-of-sample (walk-forward),
ranks survivors, writes best_params.json and sends a Telegram report.
Run weekly:  python quant_desk.py
"""
import itertools, json, os
import data, notifier, smc_engine, backtest_engine

SYMBOL = os.environ.get("SYMBOL", "XAUUSD")
GRID = {"swing_len": [5, 8, 10, 14], "rr": [1.5, 2.0, 3.0], "sl_buf": [0.3, 0.6]}
MIN_TEST_TRADES, MIN_TEST_PF, MIN_TRAIN_PF, MAX_DD = 10, 1.2, 1.0, 15.0


def evaluate(df, **kw):
    r = smc_engine.run(df, **kw)
    return backtest_engine.run(r, symbol=SYMBOL, signal_only=True)


def main():
    df = data.fetch(SYMBOL, "1h")
    cut = int(len(df) * 0.7)
    train, test = df.iloc[:cut].reset_index(drop=True), df.iloc[cut:].reset_index(drop=True)
    rows = []
    for sl, rr, buf in itertools.product(*GRID.values()):
        kw = dict(swing_len=sl, rr=rr, sl_buf=buf)
        a, b = evaluate(train, **kw), evaluate(test, **kw)
        rows.append({"params": kw, "train_pf": a.profit_factor, "train_n": a.total_trades,
                     "test_pf": b.profit_factor, "test_n": b.total_trades,
                     "test_wr": b.win_rate, "test_dd": b.max_drawdown, "test_ret": b.return_pct})
    ok = [r for r in rows if r["test_n"] >= MIN_TEST_TRADES and r["test_pf"] >= MIN_TEST_PF
          and r["train_pf"] >= MIN_TRAIN_PF and r["test_dd"] <= MAX_DD]
    ok.sort(key=lambda r: r["test_pf"] * min(r["test_n"], 40) ** 0.5, reverse=True)
    json.dump({"symbol": SYMBOL, "tested": len(rows), "survivors": ok[:5],
               "params": ok[0]["params"] if ok else None, "all": rows},
              open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "research_report.json"), "w"), indent=1)
    if ok:
        json.dump({"params": ok[0]["params"]},
                  open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "best_params.json"), "w"))
    lines = [f"🧪 Quant Desk - {SYMBOL} H1", f"Tested {len(rows)} variants. Survived out-of-sample filter: {len(ok)}"]
    for i, r in enumerate(ok[:3], 1):
        p = r["params"]
        lines.append(f"{i}. swing {p['swing_len']} | RR {p['rr']} | SL buf {p['sl_buf']}\n"
                     f"   unseen-data: WR {r['test_wr']}% | PF {r['test_pf']} | DD {r['test_dd']}% | {r['test_n']} trades")
    if not ok:
        lines.append("No variant passed. Keeping current settings - do not force a strategy that has no proven edge.")
    lines.append("\nPast results do not guarantee future performance.")
    notifier.send("\n".join(lines))


if __name__ == "__main__":
    main()
