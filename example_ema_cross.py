"""Example custom strategy. Copy this file, rename it, edit signals(), set ENABLED = True.
Any .py file in this folder with ENABLED = True is run by the hourly scanner:
its signals get Telegram/ntfy alerts and are scored in the Forward journal under its NAME.

signals(df) gets a pandas DataFrame of CLOSED H1 candles with columns:
    timestamp, open, high, low, close, volume
and returns a list of dicts: {"index": row_number, "kind": "BUY" or "SELL", "sl": price, "tp": price}
(optional "entry"; default = that candle's close). Only signals on the most recent bars trigger alerts.
"""
ENABLED = False          # <- set True to switch this strategy on
NAME = "ema_cross"


def signals(df):
    c = df["close"]
    fast, slow = c.ewm(span=9, adjust=False).mean(), c.ewm(span=21, adjust=False).mean()
    tr = (df["high"] - df["low"]).rolling(14).mean()
    out = []
    for i in range(30, len(df)):
        if fast.iloc[i - 1] <= slow.iloc[i - 1] and fast.iloc[i] > slow.iloc[i]:
            out.append({"index": i, "kind": "BUY", "sl": c.iloc[i] - 1.5 * tr.iloc[i], "tp": c.iloc[i] + 3 * tr.iloc[i]})
        elif fast.iloc[i - 1] >= slow.iloc[i - 1] and fast.iloc[i] < slow.iloc[i]:
            out.append({"index": i, "kind": "SELL", "sl": c.iloc[i] + 1.5 * tr.iloc[i], "tp": c.iloc[i] - 3 * tr.iloc[i]})
    return out
