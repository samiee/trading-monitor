"""Alpaca API client — positions, account, news, market data."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.historical.news import NewsClient
from alpaca.data.requests import (
    NewsRequest,
    StockBarsRequest,
    StockSnapshotRequest,
)
from alpaca.data.timeframe import TimeFrame
from alpaca.trading.client import TradingClient

from .config import settings


class AlpacaService:
    def __init__(self) -> None:
        self.trading = TradingClient(
            api_key=settings.alpaca_api_key,
            secret_key=settings.alpaca_secret_key,
            paper=settings.alpaca_paper,
        )
        self.data = StockHistoricalDataClient(
            api_key=settings.alpaca_api_key,
            secret_key=settings.alpaca_secret_key,
        )
        self.news = NewsClient(
            api_key=settings.alpaca_api_key,
            secret_key=settings.alpaca_secret_key,
        )

    # --- Account & positions ---
    def get_account(self) -> dict[str, Any]:
        a = self.trading.get_account()
        return {
            "equity": float(a.equity),
            "cash": float(a.cash),
            "buying_power": float(a.buying_power),
            "portfolio_value": float(a.portfolio_value),
            "last_equity": float(a.last_equity),
            "day_pnl": float(a.equity) - float(a.last_equity),
            "day_pnl_pct": (
                (float(a.equity) - float(a.last_equity)) / float(a.last_equity) * 100
                if float(a.last_equity)
                else 0.0
            ),
        }

    def get_positions(self) -> list[dict[str, Any]]:
        positions = self.trading.get_all_positions()
        out = []
        for p in positions:
            out.append(
                {
                    "symbol": p.symbol,
                    "qty": float(p.qty),
                    "avg_entry": float(p.avg_entry_price),
                    "current_price": float(p.current_price),
                    "market_value": float(p.market_value),
                    "cost_basis": float(p.cost_basis),
                    "unrealized_pl": float(p.unrealized_pl),
                    "unrealized_plpc": float(p.unrealized_plpc) * 100,
                    "change_today_pct": float(p.change_today) * 100,
                    "side": p.side.value if hasattr(p.side, "value") else str(p.side),
                }
            )
        return out

    # --- Market data ---
    def get_snapshots(self, symbols: list[str]) -> dict[str, Any]:
        if not symbols:
            return {}
        req = StockSnapshotRequest(symbol_or_symbols=symbols)
        return self.data.get_stock_snapshot(req)

    def get_bars(
        self, symbol: str, days: int = 30, timeframe: TimeFrame = TimeFrame.Day
    ) -> Any:
        end = datetime.now(timezone.utc)
        start = end - timedelta(days=days)
        req = StockBarsRequest(
            symbol_or_symbols=symbol, timeframe=timeframe, start=start, end=end
        )
        return self.data.get_stock_bars(req).df

    # --- News ---
    def get_news(
        self, symbols: list[str] | None = None, limit: int = 20
    ) -> list[dict[str, Any]]:
        req = NewsRequest(
            symbols=",".join(symbols) if symbols else None,
            limit=limit,
        )
        resp = self.news.get_news(req)
        items = []
        for n in resp.data.get("news", []):
            items.append(
                {
                    "id": n.id,
                    "headline": n.headline,
                    "summary": n.summary,
                    "symbols": n.symbols,
                    "url": n.url,
                    "source": n.source,
                    "created_at": n.created_at.isoformat() if n.created_at else None,
                }
            )
        return items


alpaca = AlpacaService()
