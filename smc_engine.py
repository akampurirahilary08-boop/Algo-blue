"""
SMC ENGINE
Ports the Pine Script SMC Full Strategy v3 logic to Python.
Implements: Swing H/L, BOS, CHoCH, Order Blocks, FVG, Liquidity, Two-stage signals.
No look-ahead bias: every calculation uses only past bars.
"""

import pandas as pd
import numpy as np
from dataclasses import dataclass, field
from typing import Optional


# ─── DATA CLASSES ─────────────────────────────────────────────────────────────

@dataclass
class SwingPoint:
    index: int
    price: float
    kind:  str   # "HH","HL","LH","LL"

@dataclass
class OrderBlock:
    start_idx: int
    end_idx:   int
    high:  float
    low:   float
    kind:  str    # "demand" | "supply" | "breaker_dem" | "breaker_sup"
    high_prob: bool = False

@dataclass
class FVG:
    start_idx: int
    end_idx:   int
    top:   float
    bot:   float
    kind:  str    # "bull" | "bear"
    mid:   float  = 0.0

    def __post_init__(self):
        self.mid = (self.top + self.bot) / 2

@dataclass
class LiquidityZone:
    index: int
    price: float
    kind:  str    # "BSL" | "SSL"

@dataclass
class Signal:
    index:     int
    timestamp: object
    kind:      str    # "LONG" | "SHORT"
    stage:     str    # "HEADS_UP" | "SIGNAL"
    entry:     float
    sl:        float
    tp:        float
    rr:        float
    atr:       float


@dataclass
class SMCResult:
    df:            pd.DataFrame
    swings:        list[SwingPoint]      = field(default_factory=list)
    bos_events:    list[dict]            = field(default_factory=list)
    order_blocks:  list[OrderBlock]      = field(default_factory=list)
    fvgs:          list[FVG]             = field(default_factory=list)
    liquidity:     list[LiquidityZone]   = field(default_factory=list)
    signals:       list[Signal]          = field(default_factory=list)


# ─── HELPERS ──────────────────────────────────────────────────────────────────

def _atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    hi, lo, cl = df["high"], df["low"], df["close"]
    prev_cl = cl.shift(1)
    tr = pd.concat([
        hi - lo,
        (hi - prev_cl).abs(),
        (lo - prev_cl).abs()
    ], axis=1).max(axis=1)
    return tr.ewm(span=period, adjust=False).mean()


def _pivot_high(series: pd.Series, left: int, right: int) -> pd.Series:
    """Returns series with pivot high values (NaN where not a pivot)."""
    result = pd.Series(np.nan, index=series.index)
    for i in range(left, len(series) - right):
        window = series.iloc[i - left: i + right + 1]
        if series.iloc[i] == window.max():
            result.iloc[i] = series.iloc[i]
    return result


def _pivot_low(series: pd.Series, left: int, right: int) -> pd.Series:
    result = pd.Series(np.nan, index=series.index)
    for i in range(left, len(series) - right):
        window = series.iloc[i - left: i + right + 1]
        if series.iloc[i] == window.min():
            result.iloc[i] = series.iloc[i]
    return result


# ─── MAIN ENGINE ──────────────────────────────────────────────────────────────

def run(
    df: pd.DataFrame,
    swing_len:  int   = 10,
    ob_len:     int   = 8,
    ob_ext:     int   = 15,
    fvg_ext:    int   = 10,
    liq_len:    int   = 20,
    rr:         float = 2.0,
    sl_buf:     float = 0.3,
    nd:         int   = 2,
) -> SMCResult:
    """
    Run the full SMC analysis on a DataFrame with columns:
    timestamp, open, high, low, close, volume
    Returns SMCResult with all detected elements and signals.
    """
    df = df.copy().reset_index(drop=True)
    n  = len(df)

    # ── ATR ───────────────────────────────────────────────────────────────────
    df["atr"] = _atr(df, 14)

    # ── PIVOT HIGHS / LOWS ────────────────────────────────────────────────────
    ph_series = _pivot_high(df["high"], swing_len, swing_len)
    pl_series = _pivot_low(df["low"],   swing_len, swing_len)

    # ── BUILD SWING SEQUENCE (HH/HL/LH/LL) ───────────────────────────────────
    swings: list[SwingPoint] = []
    prev_ph = None
    prev_pl = None
    for i in range(n):
        if not np.isnan(ph_series.iloc[i]):
            kind = "HH" if (prev_ph is not None and ph_series.iloc[i] > prev_ph) else "LH"
            swings.append(SwingPoint(i, ph_series.iloc[i], kind))
            prev_ph = ph_series.iloc[i]
        if not np.isnan(pl_series.iloc[i]):
            kind = "HL" if (prev_pl is not None and pl_series.iloc[i] > prev_pl) else "LL"
            swings.append(SwingPoint(i, pl_series.iloc[i], kind))
            prev_pl = pl_series.iloc[i]

    # ── BOS / CHoCH ───────────────────────────────────────────────────────────
    is_bull    = True
    last_ph    = None
    last_pl    = None
    bos_events: list[dict] = []
    bos_up_idx: list[int]  = []
    bos_dn_idx: list[int]  = []
    choch_up_idx: list[int] = []
    choch_dn_idx: list[int] = []

    # Tracks per-bar whether a BOS/CHoCH happened
    df["bos_up"]    = False
    df["bos_dn"]    = False
    df["choch_up"]  = False
    df["choch_dn"]  = False
    df["is_bull"]   = True

    for i in range(1, n):
        ph_val = ph_series.iloc[i - swing_len] if i >= swing_len else np.nan
        pl_val = pl_series.iloc[i - swing_len] if i >= swing_len else np.nan

        if not np.isnan(ph_val):
            last_ph = ph_val
        if not np.isnan(pl_val):
            last_pl = pl_val

        cl    = df["close"].iloc[i]
        cl_1  = df["close"].iloc[i - 1]

        # BOS Up
        if last_ph is not None and cl > last_ph and cl_1 <= last_ph:
            choch = not is_bull
            is_bull = True
            if choch:
                df.at[i, "choch_up"] = True
                choch_up_idx.append(i)
                bos_events.append({"index": i, "price": last_ph, "kind": "choch_up"})
            else:
                df.at[i, "bos_up"] = True
                bos_up_idx.append(i)
                bos_events.append({"index": i, "price": last_ph, "kind": "bos_up"})

        # BOS Down
        elif last_pl is not None and cl < last_pl and cl_1 >= last_pl:
            choch = is_bull
            is_bull = False
            if choch:
                df.at[i, "choch_dn"] = True
                choch_dn_idx.append(i)
                bos_events.append({"index": i, "price": last_pl, "kind": "choch_dn"})
            else:
                df.at[i, "bos_dn"] = True
                bos_dn_idx.append(i)
                bos_events.append({"index": i, "price": last_pl, "kind": "bos_dn"})

        df.at[i, "is_bull"] = is_bull

    # ── ORDER BLOCKS ──────────────────────────────────────────────────────────
    order_blocks: list[OrderBlock] = []

    def find_ob(bos_i: int, direction: str, is_choch: bool):
        """Find the last candle of opposite colour before the BOS."""
        for j in range(1, ob_len + 1):
            k = bos_i - j
            if k < 0:
                break
            o, c = df["open"].iloc[k], df["close"].iloc[k]
            if direction == "up" and c < o:   # bearish candle → demand OB
                if df["close"].iloc[bos_i] > df["high"].iloc[k]:
                    order_blocks.append(OrderBlock(
                        start_idx=k, end_idx=k + ob_ext,
                        high=df["high"].iloc[k], low=df["low"].iloc[k],
                        kind="demand", high_prob=is_choch
                    ))
                    return
            elif direction == "dn" and c > o:  # bullish candle → supply OB
                if df["close"].iloc[bos_i] < df["low"].iloc[k]:
                    order_blocks.append(OrderBlock(
                        start_idx=k, end_idx=k + ob_ext,
                        high=df["high"].iloc[k], low=df["low"].iloc[k],
                        kind="supply", high_prob=is_choch
                    ))
                    return

    def find_bb(bos_i: int, direction: str):
        """Breaker block: OB that got broken through."""
        for j in range(1, ob_len * 2 + 1):
            k = bos_i - j
            if k < 0:
                break
            o, c = df["open"].iloc[k], df["close"].iloc[k]
            if direction == "dn" and c < o:
                if df["close"].iloc[bos_i] < df["low"].iloc[k]:
                    order_blocks.append(OrderBlock(
                        start_idx=k, end_idx=k + ob_ext,
                        high=df["high"].iloc[k], low=df["low"].iloc[k],
                        kind="breaker_sup"
                    ))
                    return
            elif direction == "up" and c > o:
                if df["close"].iloc[bos_i] > df["high"].iloc[k]:
                    order_blocks.append(OrderBlock(
                        start_idx=k, end_idx=k + ob_ext,
                        high=df["high"].iloc[k], low=df["low"].iloc[k],
                        kind="breaker_dem"
                    ))
                    return

    for i in bos_up_idx:
        find_ob(i, "up", False)
        find_bb(i, "up")
    for i in choch_up_idx:
        find_ob(i, "up", True)

    for i in bos_dn_idx:
        find_ob(i, "dn", False)
        find_bb(i, "dn")
    for i in choch_dn_idx:
        find_ob(i, "dn", True)

    # ── FAIR VALUE GAPS ───────────────────────────────────────────────────────
    fvgs: list[FVG] = []
    for i in range(2, n):
        lo_0 = df["low"].iloc[i]
        hi_2 = df["high"].iloc[i - 2]
        cl_1 = df["close"].iloc[i - 1]
        op_1 = df["open"].iloc[i - 1]
        hi_0 = df["high"].iloc[i]
        lo_2 = df["low"].iloc[i - 2]

        if lo_0 > hi_2 and cl_1 > op_1:   # bullish FVG
            fvgs.append(FVG(start_idx=i-2, end_idx=i-2+fvg_ext,
                            top=lo_0, bot=hi_2, kind="bull"))
        elif hi_0 < lo_2 and cl_1 < op_1: # bearish FVG
            fvgs.append(FVG(start_idx=i-2, end_idx=i-2+fvg_ext,
                            top=lo_2, bot=hi_0, kind="bear"))

    # ── LIQUIDITY ZONES ───────────────────────────────────────────────────────
    liquidity: list[LiquidityZone] = []
    for i in range(1, n):
        atr_i = df["atr"].iloc[i]
        hi    = df["high"].iloc[i]
        lo    = df["low"].iloc[i]
        hi_1  = df["high"].iloc[i-1]
        lo_1  = df["low"].iloc[i-1]
        liq_hi = df["high"].iloc[max(0, i-liq_len):i+1].max()
        liq_lo = df["low"].iloc[max(0, i-liq_len):i+1].min()
        if abs(hi - hi_1) < atr_i * 0.08 and hi == liq_hi:
            liquidity.append(LiquidityZone(i, hi, "BSL"))
        if abs(lo - lo_1) < atr_i * 0.08 and lo == liq_lo:
            liquidity.append(LiquidityZone(i, lo, "SSL"))

    # ── TWO-STAGE SIGNAL SYSTEM ───────────────────────────────────────────────
    # Stage 1 — HEADS UP: fires on CHoCH alone
    # Stage 2 — SIGNAL:   fires when CHoCH + FVG appear on same or adjacent bar
    signals: list[Signal] = []
    fvg_bull_bars = {f.start_idx for f in fvgs if f.kind == "bull"}
    fvg_bear_bars = {f.start_idx for f in fvgs if f.kind == "bear"}

    def _near_fvg(idx: int, kind: str, window: int = 3) -> bool:
        # FVG starting at bar s is only confirmed at bar s+2, so only count
        # gaps already complete at bar idx (no look-ahead).
        s = set(range(idx - window, idx - 1))
        if kind == "bull":
            return bool(s & fvg_bull_bars)
        return bool(s & fvg_bear_bars)

    for i in choch_up_idx:
        atr_v = df["atr"].iloc[i]
        entry = df["close"].iloc[i]
        sl    = entry - atr_v * (sl_buf + 1.2)
        sl_d  = entry - sl
        tp    = entry + sl_d * rr
        has_fvg = _near_fvg(i, "bull")
        stage   = "SIGNAL" if has_fvg else "HEADS_UP"
        signals.append(Signal(
            index=i, timestamp=df["timestamp"].iloc[i],
            kind="LONG", stage=stage,
            entry=round(entry, nd), sl=round(sl, nd),
            tp=round(tp, nd), rr=rr, atr=round(atr_v, nd)
        ))

    for i in choch_dn_idx:
        atr_v = df["atr"].iloc[i]
        entry = df["close"].iloc[i]
        sl    = entry + atr_v * (sl_buf + 1.2)
        sl_d  = sl - entry
        tp    = entry - sl_d * rr
        has_fvg = _near_fvg(i, "bear")
        stage   = "SIGNAL" if has_fvg else "HEADS_UP"
        signals.append(Signal(
            index=i, timestamp=df["timestamp"].iloc[i],
            kind="SHORT", stage=stage,
            entry=round(entry, nd), sl=round(sl, nd),
            tp=round(tp, nd), rr=rr, atr=round(atr_v, nd)
        ))

    signals.sort(key=lambda s: s.index)

    return SMCResult(
        df=df,
        swings=swings,
        bos_events=bos_events,
        order_blocks=order_blocks,
        fvgs=fvgs,
        liquidity=liquidity,
        signals=signals,
    )
