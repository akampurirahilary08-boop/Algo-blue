"""Market data via yfinance (works on GitHub Actions / any normal internet)."""
import pandas as pd

TICKERS = {"XAUUSD": "GC=F", "EURUSD": "EURUSD=X", "GBPUSD": "GBPUSD=X", "BTCUSD": "BTC-USD"}
PERIOD = {"15m": "60d", "30m": "60d", "1h": "730d", "1d": "5y"}


def fetch(symbol="XAUUSD", interval="1h", bars=None):
    import yfinance as yf
    df = yf.download(TICKERS.get(symbol, symbol), period=PERIOD.get(interval, "730d"),
                     interval=interval, auto_adjust=True, progress=False)
    if df is None or df.empty:
        raise RuntimeError(f"No data returned for {symbol}")
    df = df.reset_index()
    df.columns = [c[0] if isinstance(c, tuple) else c for c in df.columns]
    tcol = "Datetime" if "Datetime" in df.columns else "Date"
    df = df.rename(columns={tcol: "timestamp", "Open": "open", "High": "high",
                            "Low": "low", "Close": "close", "Volume": "volume"})
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    df = df[["timestamp", "open", "high", "low", "close", "volume"]].dropna()
    # drop the still-forming candle so signals only use closed bars
    step = df["timestamp"].diff().median()
    if pd.Timestamp.now(tz="UTC") < df["timestamp"].iloc[-1] + step:
        df = df.iloc[:-1]
    return (df.tail(bars) if bars else df).reset_index(drop=True)
