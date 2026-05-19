"""APScheduler jobs."""
from __future__ import annotations

import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from .alpaca_client import alpaca
from .analyzer import evaluate_positions, format_midday_report
from .config import settings
from .scanner import format_movers_message, scan_movers
from .strategy import risk_scorer
from .telegram_bot import send_message

log = logging.getLogger(__name__)


async def midday_report_job() -> None:
    """Generate and send the daily midday report."""
    try:
        account = alpaca.get_account()
        positions = alpaca.get_positions()
        symbols = [p["symbol"] for p in positions]
        alerts = evaluate_positions(positions, account["portfolio_value"])

        news_by_symbol: dict[str, list] = {}
        if symbols:
            news = alpaca.get_news(symbols=symbols, limit=15)
            for item in news:
                for s in item["symbols"]:
                    if s in symbols:
                        news_by_symbol.setdefault(s, []).append(item)

        report = format_midday_report(account, positions, alerts, news_by_symbol)
        await send_message(report)

        # Also send a movers scan
        movers = scan_movers()
        await send_message(format_movers_message(movers))

    except Exception as e:
        log.exception("Midday report failed")
        await send_message(f"⚠️ Report job failed: {e}")


async def risk_score_job(session_label: str = "") -> None:
    """Scheduled risk score alert (pre-open / mid-day / pre-close)."""
    try:
        risk_scorer.invalidate_cache()
        score_data = risk_scorer.get_current_score()
        s = score_data["composite_score"]
        level = score_data["risk_level"]
        tag = f" [{session_label}]" if session_label else ""

        if s >= settings.risk_alert_threshold:
            msg = risk_scorer.format_risk_alert(score_data)
            await send_message(f"📊{tag}\n{msg}")
        elif s < 30:
            await send_message(f"🟢{tag} Risk score: {s}/100 — all clear")
        else:
            await send_message(f"🟡{tag} Risk score: {s}/100 — {level}")
    except Exception as e:
        log.exception("Risk score job failed")
        await send_message(f"⚠️ Risk score job failed: {e}")


async def risk_preopen_job() -> None:
    await risk_score_job("Pre-Open 🇺🇸")


async def risk_midday_job() -> None:
    await risk_score_job("Mid-Day")


async def risk_preclose_job() -> None:
    await risk_score_job("Pre-Close")


async def risk_live_monitor_job() -> None:
    """Runs every 30 min during market hours — only alerts on high risk."""
    try:
        risk_scorer.invalidate_cache()
        score_data = risk_scorer.get_current_score()
        s = score_data["composite_score"]

        if s >= 70:
            msg = risk_scorer.format_risk_alert(score_data)
            await send_message(f"🚨 <b>LIVE ALERT — Risk spike detected!</b>\n\n{msg}")
    except Exception as e:
        log.exception("Live risk monitor failed")


def setup_scheduler() -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone="UTC")
    scheduler.add_job(
        midday_report_job,
        CronTrigger(
            hour=settings.midday_report_hour_utc,
            minute=settings.midday_report_minute_utc,
            day_of_week="mon-fri",
        ),
        id="midday_report",
        replace_existing=True,
    )
    # Risk score: before US open — 11:00 UTC (14:00 SAT)
    scheduler.add_job(
        risk_preopen_job,
        CronTrigger(hour=11, minute=0, day_of_week="mon-fri"),
        id="risk_preopen",
        replace_existing=True,
    )
    # Risk score: mid trading — 16:30 UTC (19:30 SAT)
    scheduler.add_job(
        risk_midday_job,
        CronTrigger(hour=16, minute=30, day_of_week="mon-fri"),
        id="risk_midday",
        replace_existing=True,
    )
    # Risk score: before US close — 19:30 UTC (22:30 SAT)
    scheduler.add_job(
        risk_preclose_job,
        CronTrigger(hour=19, minute=30, day_of_week="mon-fri"),
        id="risk_preclose",
        replace_existing=True,
    )
    # Live monitor: every 30 min during US market hours (13:30-20:00 UTC)
    # Only sends alert when risk >= 70
    scheduler.add_job(
        risk_live_monitor_job,
        CronTrigger(hour="13-19", minute="0,30", day_of_week="mon-fri"),
        id="risk_live_monitor",
        replace_existing=True,
    )
    return scheduler
