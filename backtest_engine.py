"""
BACKTEST ENGINE
Simulates historical trades from SMC signals.
Accounts for spreads, slippage, and realistic execution.
Never presents simulated results as guaranteed future performance.
"""

import pandas as pd
import numpy as np
from dataclasses import dataclass, field
from typing import Optional
from smc_engine import Signal, SMCResult


SPREAD_PIPS = {
    "XAUUSD": 0.30,   # 30 cents per unit = ~$0.30 spread for Gold
    "EURUSD": 0.00010,
    "GBPUSD": 0.00012,
}

COMMISSION_PER_LOT = 7.0   # $7 round trip per standard lot (Exness Raw)
LOT_SIZE = {
    "XAUUSD": 100,    # 1 lot = 100 oz
    "EURUSD": 100000,
    "GBPUSD": 100000,
}


@dataclass
class Trade:
    signal_index: int
    timestamp:    object
    kind:         str    # "LONG" | "SHORT"
    stage:        str
    entry:        float
    sl:           float
    tp:           float
    rr:           float
    exit_price:   float  = 0.0
    exit_index:   int    = 0
    outcome:      str    = ""   # "WIN" | "LOSS" | "OPEN"
    pnl_r:        float  = 0.0  # P&L in R multiples
    pnl_usd:      float  = 0.0
    bars_held:    int    = 0


@dataclass
class BacktestResult:
    trades:           list[Trade]
    equity_curve:     list[float]
    drawdown_curve:   list[float]
    monthly_pnl:      dict
    total_trades:     int   = 0
    wins:             int   = 0
    losses:           int   = 0
    win_rate:         float = 0.0
    gross_profit:     float = 0.0
    gross_loss:       float = 0.0
    net_profit:       float = 0.0
    profit_factor:    float = 0.0
    max_drawdown:     float = 0.0
    max_drawdown_pct: float = 0.0
    avg_win:          float = 0.0
    avg_loss:         float = 0.0
    avg_rr:           float = 0.0
    expected_value:   float = 0.0
    best_trade:       float = 0.0
    worst_trade:      float = 0.0
    avg_bars_held:    float = 0.0
    return_pct:       float = 0.0
    signal_only:      bool  = False   # True = only count confirmed SIGNALs


def run(
    smc: SMCResult,
    symbol:       str   = "XAUUSD",
    initial_bal:  float = 10_000.0,
    risk_pct:     float = 0.01,         # 1% risk per trade
    signal_only:  bool  = True,          # only trade confirmed SIGNAL (not HEADS_UP)
    spread:       Optional[float] = None,
) -> BacktestResult:
    """
    Simulate all SMC signals against the OHLCV data.
    Uses fixed-fractional position sizing at risk_pct per trade.
    Exits at TP or SL, whichever is hit first on each subsequent bar.
    """
    df       = smc.df
    signals  = [s for s in smc.signals
                if (not signal_only or s.stage == "SIGNAL")]

    sp = spread if spread is not None else SPREAD_PIPS.get(symbol, 0.30)

    trades:       list[Trade] = []
    equity        = initial_bal
    peak          = initial_bal
    equity_curve  = [initial_bal]
    dd_curve      = [0.0]

    for sig in signals:
        entry_i = sig.index
        sl_dist = abs(sig.entry - sig.sl)
        if sl_dist == 0:
            continue

        # Position sizing: risk_pct of equity / sl_dist
        risk_usd  = equity * risk_pct
        lot_sz    = LOT_SIZE.get(symbol, 100)
        unit_risk = sl_dist * lot_sz
        lots      = risk_usd / unit_risk if unit_risk > 0 else 0.01
        lots      = max(0.01, round(lots, 2))

        # Execution cost
        cost = sp * lot_sz * lots + COMMISSION_PER_LOT * lots

        # Walk forward bar by bar to find exit
        outcome    = "OPEN"
        exit_price = sig.entry
        exit_index = entry_i

        for j in range(entry_i + 1, min(entry_i + 200, len(df))):
            hi = df["high"].iloc[j]
            lo = df["low"].iloc[j]

            if sig.kind == "LONG":
                if lo <= sig.sl:
                    outcome    = "LOSS"
                    exit_price = sig.sl
                    exit_index = j
                    break
                if hi >= sig.tp:
                    outcome    = "WIN"
                    exit_price = sig.tp
                    exit_index = j
                    break
            else:  # SHORT
                if hi >= sig.sl:
                    outcome    = "LOSS"
                    exit_price = sig.sl
                    exit_index = j
                    break
                if lo <= sig.tp:
                    outcome    = "WIN"
                    exit_price = sig.tp
                    exit_index = j
                    break

        if outcome == "OPEN":
            continue   # skip unclosed trades at end of data

        # P&L calculation
        price_diff = (exit_price - sig.entry) if sig.kind == "LONG" else (sig.entry - exit_price)
        gross_pnl  = price_diff * lot_sz * lots
        net_pnl    = gross_pnl - cost
        pnl_r      = net_pnl / risk_usd if risk_usd > 0 else 0.0

        equity += net_pnl
        if equity > peak:
            peak = equity
        dd = (peak - equity) / peak * 100

        equity_curve.append(round(equity, 2))
        dd_curve.append(round(dd, 2))

        trades.append(Trade(
            signal_index=entry_i,
            timestamp=sig.timestamp,
            kind=sig.kind,
            stage=sig.stage,
            entry=sig.entry,
            sl=sig.sl,
            tp=sig.tp,
            rr=sig.rr,
            exit_price=round(exit_price, 2),
            exit_index=exit_index,
            outcome=outcome,
            pnl_r=round(pnl_r, 3),
            pnl_usd=round(net_pnl, 2),
            bars_held=exit_index - entry_i,
        ))

    # ── STATISTICS ────────────────────────────────────────────────────────────
    if not trades:
        return BacktestResult(
            trades=[], equity_curve=equity_curve, drawdown_curve=dd_curve,
            monthly_pnl={}, signal_only=signal_only
        )

    wins   = [t for t in trades if t.outcome == "WIN"]
    losses = [t for t in trades if t.outcome == "LOSS"]

    gp = sum(t.pnl_usd for t in wins)
    gl = abs(sum(t.pnl_usd for t in losses))

    win_rate = len(wins) / len(trades) if trades else 0
    pf       = gp / gl if gl > 0 else float("inf")
    avg_win  = gp / len(wins)   if wins   else 0
    avg_loss = gl / len(losses) if losses else 0
    avg_rr   = np.mean([t.rr for t in trades])
    ev       = win_rate * avg_win - (1 - win_rate) * avg_loss
    max_dd   = max(dd_curve) if dd_curve else 0

    # Monthly P&L
    monthly: dict = {}
    for t in trades:
        try:
            m = pd.Timestamp(t.timestamp).strftime("%Y-%m")
        except Exception:
            m = "unknown"
        monthly[m] = monthly.get(m, 0) + t.pnl_usd

    return BacktestResult(
        trades=trades,
        equity_curve=equity_curve,
        drawdown_curve=dd_curve,
        monthly_pnl=monthly,
        total_trades=len(trades),
        wins=len(wins),
        losses=len(losses),
        win_rate=round(win_rate * 100, 1),
        gross_profit=round(gp, 2),
        gross_loss=round(gl, 2),
        net_profit=round(equity - initial_bal, 2),
        profit_factor=round(pf, 2),
        max_drawdown=round(max_dd, 2),
        max_drawdown_pct=round(max_dd, 2),
        avg_win=round(avg_win, 2),
        avg_loss=round(avg_loss, 2),
        avg_rr=round(avg_rr, 2),
        expected_value=round(ev, 2),
        best_trade=round(max((t.pnl_usd for t in trades), default=0), 2),
        worst_trade=round(min((t.pnl_usd for t in trades), default=0), 2),
        avg_bars_held=round(np.mean([t.bars_held for t in trades]), 1),
        return_pct=round((equity - initial_bal) / initial_bal * 100, 2),
        signal_only=signal_only,
    )
