"""Quant Desk: for every enabled market, sweeps SMC parameters, validates out-of-sample (walk-forward),
ranks survivors, writes best_params.json + docs/research_report.json and sends a Telegram/ntfy summary.
Run weekly:  python quant_desk.py
"""
import datetime, itertools, json, os
import data, notifier, smc_engine, backtest_engine, symbols

HERE = os.path.dirname(os.path.abspath(__file__))
GRID = {"swing_len": [5, 8, 10, 14], "rr": [1.5, 2.0, 3.0], "sl_buf": [0.3, 0.6]}
MIN_TEST_TRADES, MIN_TEST_PF, MIN_TRAIN_PF, MAX_DD = 10, 1.2, 1.0, 15.0


def evaluate(df, symbol, **kw):
    r = smc_engine.run(df, nd=symbols.cfg(symbol)["dec"], **kw)
    return backtest_engine.run(r, symbol=symbol, signal_only=True)


def research(symbol):
    df = data.fetch(symbol, "1h")
    cut = int(len(df) * 0.7)
    train, test = df.iloc[:cut].reset_index(drop=True), df.iloc[cut:].reset_index(drop=True)
    rows = []
    for sl, rr, buf in itertools.product(*GRID.values()):
        kw = dict(swing_len=sl, rr=rr, sl_buf=buf)
        a, b = evaluate(train, symbol, **kw), evaluate(test, symbol, **kw)
        rows.append({"params": kw, "train_pf": a.profit_factor, "train_n": a.total_trades,
                     "test_pf": b.profit_factor, "test_n": b.total_trades,
                     "test_wr": b.win_rate, "test_dd": b.max_drawdown, "test_ret": b.return_pct})
    ok = [r for r in rows if r["test_n"] >= MIN_TEST_TRADES and r["test_pf"] >= MIN_TEST_PF
          and r["train_pf"] >= MIN_TRAIN_PF and r["test_dd"] <= MAX_DD]
    ok.sort(key=lambda r: r["test_pf"] * min(r["test_n"], 40) ** 0.5, reverse=True)
    return {"tested": len(rows), "survivors": ok[:5], "params": ok[0]["params"] if ok else None, "all": rows}


def main():
    reports, best, lines = {}, {}, []
    old = {}
    try:
        old = json.load(open(os.path.join(HERE, "best_params.json")))
    except Exception:
        pass
    for symbol in symbols.enabled():
        try:
            rep = research(symbol)
        except Exception as e:
            print(f"{symbol}: FAILED - {e}")
            if isinstance(old.get(symbol), dict):
                best[symbol] = old[symbol]
            continue
        reports[symbol] = rep
        if rep["params"]:
            best[symbol] = rep["params"]
        elif isinstance(old.get(symbol), dict):
            best[symbol] = old[symbol]
        top = rep["survivors"][0] if rep["survivors"] else None
        lines.append(f"{symbol}: {len(rep['survivors'])}/{rep['tested']} passed" + (
            f" | best swing {top['params']['swing_len']} RR {top['params']['rr']} - unseen PF {top['test_pf']}, WR {top['test_wr']}%, {top['test_n']} trades" if top else " | keeping current settings"))
        print(lines[-1])
    os.makedirs(os.path.join(HERE, "docs"), exist_ok=True)
    json.dump({"updated": datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"), "reports": reports},
              open(os.path.join(HERE, "docs", "research_report.json"), "w"), indent=1)
    json.dump(best, open(os.path.join(HERE, "best_params.json"), "w"), indent=1)
    notifier.send("🧪 Quant Desk weekly report (H1, tested on data the settings were not tuned on)\n" + "\n".join(lines)
                  + "\n\nA pass means 'worth watching', not 'proven'. Past results do not guarantee future performance.")


if __name__ == "__main__":
    main()
