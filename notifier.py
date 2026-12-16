"""Telegram alerts (free). Reads TELEGRAM_TOKEN and TELEGRAM_CHAT_ID from env."""
import os
import requests


def _ntfy(text):
    topic = os.environ.get("NTFY_TOPIC")
    if not topic:
        return False
    title = text.splitlines()[0].encode("utf-8")
    prio = "high" if text.startswith("🎯") else "default"
    r = requests.post(f"https://ntfy.sh/{topic}", data=text.encode("utf-8"),
                      headers={"Title": title.decode("latin-1", "ignore") or "SMC alert",
                               "Priority": prio}, timeout=20)
    return r.ok


def send(text):
    """Send to Telegram and/or ntfy, whichever is configured."""
    sent = _ntfy(text)
    token, chat = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if token and chat:
        r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                          json={"chat_id": chat, "text": text}, timeout=20)
        if not r.ok:
            print("Telegram error:", r.text)
        sent = sent or r.ok
    if not sent:
        print("[no notification channel configured] would send:\n" + text)
    return sent


def fmt_signal(sig, symbol, tf, dec=2, conf=None, rating=None):
    arrow = "LONG" if sig.kind == "LONG" else "SHORT"
    if sig.stage == "SIGNAL":
        head = f"🎯 SIGNAL - {symbol} {arrow} ({tf})"
    else:
        head = f"⚠️ HEADS UP - {symbol} {arrow} ({tf})\nCHoCH seen, waiting for FVG confirmation"
    risk = abs(sig.entry - sig.sl)
    return (f"{head}\nEntry: {sig.entry:.{dec}f}\nSL:    {sig.sl:.{dec}f}  (risk {risk:.{dec}f})\n"
            f"TP:    {sig.tp:.{dec}f}\nRR: {sig.rr}" + (f" | ATR: {sig.atr}" if sig.atr else "") + "\n"
            + (f"Confluence: {conf['score']}/3 ({conf['why']})\n" if conf else "")
            + (f"Quality: {rating['q']}/100 grade {rating['grade']} ({rating['note']})\n" if rating else "")
            + f"Time: {sig.timestamp:%Y-%m-%d %H:%M} UTC\n\nNot financial advice - check the chart before trading.")
