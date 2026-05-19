"""Movers scanner: surface tickers with unusual volume / pre-move signals.

Honest note: this is a *candidate surfacer*, not a predictor. Volume
expansion vs average + relative strength are well-known leading indicators
but they're noisy. Treat output as a watchlist, never as buy signals.
"""
from __future__ import annotations

from typing import Any

import pandas as pd

from .alpaca_client import alpaca
from .config import settings


# Default universe — Mag7 + popular liquid names. Replace with your own list
# or pull from Alpaca's most-active endpoint.
DEFAULT_UNIVERSE = [
    "AAPL", "MSFT", "GOOG", "GOOGL", "AMZN", "META", "NVDA", "TSLA",
    "AMD", "AVGO", "NFLX", "SPY", "QQQ", "IWM", "ARKK",
    "COIN", "PLTR", "SHOP", "CRWD", "SNOW", "MDB", "DDOG", "NET",
]


def scan_movers(universe: list[str] | None = None) -> list[dict[str, Any]]:
    """Score symbols by volume expansion + intraday momentum.

    Returns list of {symbol, score, volume_ratio, price_change_pct, price}.
    """
    universe = universe or DEFAULT_UNIVERSE
    results: list[dict[str, Any]] = []

    # Get snapshots (current quote + latest bar + previous daily bar)
    snapshots = alpaca.get_snapshots(universe)

    for sym, snap in snapshots.items():
        try:
            daily = snap.daily_bar
            prev = snap.previous_daily_bar
            if not daily or not prev or not prev.volume:
                continue

            price = daily.close
            if price < settings.scanner_min_price or price > settings.scanner_max_price:
                continue

            # Volume ratio: today's volume vs yesterday's
            vol_ratio = daily.volume / prev.volume if prev.volume else 0
            price_change = (price - prev.close) / prev.close * 100 if prev.close else 0

            # Composite score: weight vol expansion + momentum
            score = vol_ratio * (1 + abs(price_change) / 10)

            if vol_ratio >= settings.scanner_volume_multiplier:
                results.append(
                    {
                        "symbol": sym,
                        "score": round(score, 2),
                        "volume_ratio": round(vol_ratio, 2),
                        "price_change_pct": round(price_change, 2),
                        "price": round(price, 2),
                    }
                )
        except Exception:
            continue

    results.sort(key=lambda x: x["score"], reverse=True)
    return results


def format_movers_message(movers: list[dict[str, Any]]) -> str:
    if not movers:
        return "🔍 <b>Movers scan</b>\n<i>No unusual activity detected.</i>"
    lines = ["🔍 <b>Movers scan</b> — unusual volume + momentum"]
    lines.append("<i>Candidates only. Not buy signals.</i>")
    lines.append("")
    for m in movers[:10]:
        arrow = "📈" if m["price_change_pct"] > 0 else "📉"
        lines.append(
            f"{arrow} <code>{m['symbol']:<6}</code> "
            f"${m['price']:>7.2f}  "
            f"{m['price_change_pct']:+.2f}%  "
            f"vol×{m['volume_ratio']:.1f}"
        )
    return "\n".join(lines)
