"""Higher-timeframe confluence score (0-3) for a signal, using only data up to the signal time:
  +1  H4 trend agrees   (close > EMA20 > EMA50 for longs, the reverse for shorts)
  +1  D1 trend agrees   (close > EMA10 > EMA30 for longs, the reverse for shorts)
  +1  price location    (longs in the lower half, shorts in the upper half of the last 20 H4 candles)
Whether the score actually predicts wins is shown on the Analytics page (win rate by score)."""
import pandas as pd


def _bars(df, rule, ts):
    d = df[df["timestamp"] <= ts].set_index("timestamp")
    r = d.resample(rule).agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
    if len(r) and r.index[-1] + pd.Timedelta(rule) > ts + pd.Timedelta(minutes=1):
        r = r.iloc[:-1]                                   # drop the still-forming higher-timeframe candle
    return r


def _trend(c, fast, slow):
    if len(c) < slow + 2:
        return 0
    f, s = c.ewm(span=fast, adjust=False).mean().iloc[-1], c.ewm(span=slow, adjust=False).mean().iloc[-1]
    x = c.iloc[-1]
    return 1 if x > f > s else -1 if x < f < s else 0


def score(df, kind, ts):
    ts = pd.Timestamp(ts)
    want = 1 if kind == "LONG" else -1
    h4, d1 = _bars(df, "4h", ts), _bars(df, "1D", ts)
    a = _trend(h4["close"], 20, 50) == want
    b = _trend(d1["close"], 10, 30) == want
    z = False
    if len(h4) >= 20:
        w = h4.tail(20); lo, hi = w["low"].min(), w["high"].max()
        pos = (w["close"].iloc[-1] - lo) / (hi - lo) if hi > lo else 0.5
        z = pos < 0.5 if want == 1 else pos > 0.5
    mark = lambda ok: "✓" if ok else "✗"
    return {"score": int(a) + int(b) + int(z), "why": f"H4 {mark(a)} D1 {mark(b)} zone {mark(z)}"}
