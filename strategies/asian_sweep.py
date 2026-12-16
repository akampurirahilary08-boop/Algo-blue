"""Asian range sweep -> London reversal (H1, UTC).
1. Asian range = high/low of the 00:00-07:00 UTC candles.
2. In the London window (07:00-12:00 UTC) a candle that pokes past the range edge but CLOSES back inside = sweep.
3. Enter at that close against the sweep: SELL after a high sweep, BUY after a low sweep.
   SL just beyond the sweep wick, TP at 2R. One trade per day, first sweep only.
4. Skips days where the Asian range is tiny (<1 ATR) or huge (>6 ATR), or the stop would be >3 ATR."""
ENABLED = True
NAME = "asian_sweep"
SYMBOLS = ["XAUUSD", "XAGUSD", "EURUSD", "GBPUSD", "USDJPY", "BTCUSD", "ETHUSD", "NAS100", "USOIL"]
RR = 2.0


def signals(df):
    d = df.reset_index(drop=True)
    tr = (d["high"] - d["low"]).rolling(14).mean()
    day = d["timestamp"].dt.floor("D")
    hour = d["timestamp"].dt.hour
    out = []
    for dt in day.unique():
        m = day == dt
        asia = d[m & (hour < 7)]
        if len(asia) < 5:
            continue
        ahi, alo = asia["high"].max(), asia["low"].min()
        last_asia = asia.index[-1]
        atr = tr.iloc[last_asia]
        if not atr or not (1 * atr <= ahi - alo <= 6 * atr):
            continue
        hi_ext, lo_ext = ahi, alo                       # tracks how far price ran beyond the range today
        for i in d[m & (hour >= 7) & (hour < 12)].index:
            r = d.loc[i]
            sell = r["high"] > ahi and r["close"] < ahi
            buy = r["low"] < alo and r["close"] > alo
            hi_ext, lo_ext = max(hi_ext, r["high"]), min(lo_ext, r["low"])
            if sell == buy:                              # nothing, or both (ambiguous) -> skip bar
                continue
            if sell:
                entry, sl = r["close"], hi_ext + 0.1 * atr
                tp = entry - RR * (sl - entry)
            else:
                entry, sl = r["close"], lo_ext - 0.1 * atr
                tp = entry + RR * (entry - sl)
            if 0 < abs(entry - sl) <= 3 * atr:
                out.append({"index": int(i), "kind": "SELL" if sell else "BUY", "entry": entry, "sl": sl, "tp": tp})
            break                                        # first sweep only
    return out
