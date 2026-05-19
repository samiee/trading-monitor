"""FastAPI entrypoint."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from .alpaca_client import alpaca
from .analyzer import evaluate_positions, format_midday_report
from .backtest import backtest_portfolio, backtest_symbol
from .scanner import scan_movers
from .scheduler import midday_report_job, setup_scheduler
from .strategy import risk_scorer
from .stream import monitor
from .telegram_bot import send_message

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger(__name__)

scheduler = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global scheduler
    scheduler = setup_scheduler()
    scheduler.start()
    log.info("Scheduler started")
    await send_message("🚀 Trading monitor online")

    # Start live stream in background (non-fatal if no positions)
    try:
        await monitor.start()
    except Exception as e:
        log.warning("Live stream not started: %s", e)

    yield

    if scheduler:
        scheduler.shutdown()
    await monitor.stop()


app = FastAPI(title="Trading Monitor", lifespan=lifespan)


@app.get("/")
async def root():
    return {"status": "ok", "service": "trading-monitor"}


@app.get("/health")
async def health():
    return {"ok": True}


@app.get("/account")
async def account():
    return alpaca.get_account()


@app.get("/positions")
async def positions():
    return alpaca.get_positions()


@app.get("/news")
async def news(symbols: str | None = None, limit: int = 20):
    sym_list = symbols.split(",") if symbols else None
    return alpaca.get_news(symbols=sym_list, limit=limit)


@app.get("/scan/movers")
async def movers():
    return scan_movers()


@app.post("/report/now")
async def report_now():
    """Manually fire the midday report."""
    await midday_report_job()
    return {"sent": True}


@app.get("/alerts/check")
async def check_alerts():
    """Evaluate current positions against alert rules."""
    acct = alpaca.get_account()
    pos = alpaca.get_positions()
    alerts = evaluate_positions(pos, acct["portfolio_value"])
    return [{"symbol": a.symbol, "kind": a.kind, "severity": a.severity, "message": a.message} for a in alerts]


@app.get("/backtest/{symbol}")
async def backtest_one(symbol: str, days: int = 180):
    return backtest_symbol(symbol.upper(), days=days)


@app.post("/backtest")
async def backtest_many(symbols: list[str], days: int = 180):
    if not symbols:
        raise HTTPException(400, "symbols required")
    return backtest_portfolio([s.upper() for s in symbols], days=days)


class BuyRequest(BaseModel):
    symbol: str
    qty: float


@app.post("/buy")
async def buy(req: BuyRequest):
    """Place a market buy order (paper trading)."""
    from alpaca.trading.requests import MarketOrderRequest
    from alpaca.trading.enums import OrderSide, TimeInForce

    try:
        order_req = MarketOrderRequest(
            symbol=req.symbol.upper(),
            qty=req.qty,
            side=OrderSide.BUY,
            time_in_force=TimeInForce.DAY,
        )
        order = alpaca.trading.submit_order(order_req)
        return {
            "id": str(order.id),
            "symbol": order.symbol,
            "qty": str(order.qty),
            "status": str(order.status),
            "submitted_at": order.submitted_at.isoformat() if order.submitted_at else None,
        }
    except Exception as e:
        raise HTTPException(400, str(e))


@app.get("/strategy/score")
async def strategy_score():
    """Current composite risk score from leading indicators."""
    return risk_scorer.get_current_score()


@app.get("/strategy/signals")
async def strategy_signals():
    """Raw signal values from market indicators."""
    return risk_scorer.fetch_signals()


@app.get("/strategy/backtest")
async def strategy_backtest(days: int = 504):
    """Backtest risk score against portfolio returns."""
    pos = alpaca.get_positions()
    symbols = [p["symbol"] for p in pos] or ["AVGO", "GOOG"]
    return risk_scorer.backtest_risk_score(symbols, days=days)
