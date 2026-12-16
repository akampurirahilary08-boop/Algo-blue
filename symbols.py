"""Markets the bot scans. Edit ENABLED to add/remove. Costs are ESTIMATES in price units per unit traded
(spread + commission, Exness-style raw account). Check your own broker's numbers and adjust.
live = free public price feeds used by the dashboard's live ticker (only gold, BTC, ETH have one)."""
import os

SYMBOLS = {
    "XAUUSD": dict(name="Gold", ticker="GC=F", cost=0.37, dec=2, contract=100, quote="USD", hours="fx",
                   live=dict(label="PAXG", binance="paxgusdt", kraken="PAXG/USD", kraken_rest="PAXGUSD")),
    "XAGUSD": dict(name="Silver", ticker="SI=F", cost=0.035, dec=3, contract=5000, quote="USD", hours="fx", live=None),
    "EURUSD": dict(name="Euro / US Dollar", ticker="EURUSD=X", cost=0.00017, dec=5, contract=100000, quote="USD", hours="fx", live=None),
    "GBPUSD": dict(name="Pound / US Dollar", ticker="GBPUSD=X", cost=0.00019, dec=5, contract=100000, quote="USD", hours="fx", live=None),
    "USDJPY": dict(name="US Dollar / Yen", ticker="USDJPY=X", cost=0.02, dec=3, contract=100000, quote="JPY", hours="fx", live=None),
    "AUDUSD": dict(name="Aussie / US Dollar", ticker="AUDUSD=X", cost=0.00018, dec=5, contract=100000, quote="USD", hours="fx", live=None),
    "BTCUSD": dict(name="Bitcoin", ticker="BTC-USD", cost=30.0, dec=2, contract=1, quote="USD", hours="24x7",
                   live=dict(label="BTC", binance="btcusdt", kraken="BTC/USD", kraken_rest="XBTUSD")),
    "ETHUSD": dict(name="Ethereum", ticker="ETH-USD", cost=2.0, dec=2, contract=1, quote="USD", hours="24x7",
                   live=dict(label="ETH", binance="ethusdt", kraken="ETH/USD", kraken_rest="ETHUSD")),
    "NAS100": dict(name="Nasdaq 100 (futures)", ticker="NQ=F", cost=2.0, dec=2, contract=1, quote="USD", hours="fx", live=None),
    "USOIL": dict(name="US Oil WTI (futures)", ticker="CL=F", cost=0.04, dec=2, contract=1000, quote="USD", hours="fx", live=None),
}
DEFAULT_ENABLED = ["XAUUSD", "XAGUSD", "EURUSD", "GBPUSD", "USDJPY", "BTCUSD", "ETHUSD", "NAS100", "USOIL"]


def enabled():
    env = os.environ.get("SMC_SYMBOLS", "").replace(" ", "")
    names = [s for s in env.split(",") if s] if env else DEFAULT_ENABLED
    return [s for s in names if s in SYMBOLS]


def cfg(symbol):
    return SYMBOLS.get(symbol, SYMBOLS["XAUUSD"])


def cost(symbol):
    return cfg(symbol)["cost"]
