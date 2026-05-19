"""Simple backtester for the alert/recommendation rules.

This is intentionally minimal — it replays daily bars and simulates what
*would* have happened if you'd opened a position and applied the stop-loss /
take-profit thresholds. Use it to tune thresholds, not as a strategy claim.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd

from .alpaca_client import alpaca
from .config import settings


@dataclass
class Trade:
    symbol: str
    entry_date: str
    entry_price: float
    exit_date: str
    exit_price: float
    pnl_pct: float
    reason: str  # 'stop_loss' | 'take_profit' | 'end_of_period'


def backtest_symbol(
    symbol: str,
    days: int = 180,
    stop_loss_pct: float | None = None,
    take_profit_pct: float | None = None,
) -> dict[str, Any]:
    """Buy-and-monitor backtest: enter at first bar, exit on TP/SL.

    Not a real strategy — just shows how the thresholds would have performed
    on a single entry. Extend with entry rules (e.g. unusual volume) for
    something closer to a system.
    """
    sl = stop_loss_pct if stop_loss_pct is not None else settings.stop_loss_pct
    tp = take_profit_pct if take_profit_pct is not None else settings.take_profit_pct

    bars = alpaca.get_bars(symbol, days=days)
    if bars is None or bars.empty:
        return {"symbol": symbol, "trades": [], "error": "no data"}

    # Flatten multi-index if needed
    if isinstance(bars.index, pd.MultiIndex):
        bars = bars.xs(symbol, level=0)

    entry_price = bars.iloc[0]["close"]
    entry_date = str(bars.index[0].date())

    exit_price = None
    exit_date = None
    reason = "end_of_period"

    for ts, row in bars.iterrows():
        change = (row["close"] - entry_price) / entry_price * 100
        if change <= sl:
            exit_price = row["close"]
            exit_date = str(ts.date())
            reason = "stop_loss"
            break
        if change >= tp:
            exit_price = row["close"]
            exit_date = str(ts.date())
            reason = "take_profit"
            break

    if exit_price is None:
        exit_price = bars.iloc[-1]["close"]
        exit_date = str(bars.index[-1].date())

    pnl_pct = (exit_price - entry_price) / entry_price * 100
    trade = Trade(
        symbol=symbol,
        entry_date=entry_date,
        entry_price=round(entry_price, 2),
        exit_date=exit_date,
        exit_price=round(exit_price, 2),
        pnl_pct=round(pnl_pct, 2),
        reason=reason,
    )
    return {"symbol": symbol, "trade": trade.__dict__}


def backtest_portfolio(symbols: list[str], days: int = 180) -> dict[str, Any]:
    results = [backtest_symbol(s, days=days) for s in symbols]
    valid = [r["trade"] for r in results if "trade" in r]
    if not valid:
        return {"results": results, "summary": {}}

    pnls = [t["pnl_pct"] for t in valid]
    wins = [p for p in pnls if p > 0]
    return {
        "results": results,
        "summary": {
            "n_trades": len(valid),
            "win_rate": round(len(wins) / len(valid) * 100, 1),
            "avg_pnl_pct": round(sum(pnls) / len(pnls), 2),
            "best": round(max(pnls), 2),
            "worst": round(min(pnls), 2),
        },
    }
