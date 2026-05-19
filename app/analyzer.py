"""Analysis: alerts, recommendations, report formatting."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .config import settings


@dataclass
class Alert:
    symbol: str
    kind: str  # 'stop_loss' | 'take_profit' | 'unusual_move' | 'oversize'
    severity: str  # 'info' | 'warn' | 'critical'
    message: str


def evaluate_positions(
    positions: list[dict[str, Any]], portfolio_value: float
) -> list[Alert]:
    """Run rule-based checks against positions."""
    alerts: list[Alert] = []
    for p in positions:
        sym = p["symbol"]
        pl_pct = p["unrealized_plpc"]
        today_pct = p["change_today_pct"]
        weight = (p["market_value"] / portfolio_value * 100) if portfolio_value else 0

        if pl_pct <= settings.stop_loss_pct:
            alerts.append(
                Alert(
                    sym,
                    "stop_loss",
                    "critical",
                    f"🔴 <b>{sym}</b> hit stop-loss threshold: "
                    f"{pl_pct:.2f}% unrealized (≤ {settings.stop_loss_pct}%)",
                )
            )
        elif pl_pct >= settings.take_profit_pct:
            alerts.append(
                Alert(
                    sym,
                    "take_profit",
                    "info",
                    f"🟢 <b>{sym}</b> hit take-profit threshold: "
                    f"+{pl_pct:.2f}% unrealized (≥ {settings.take_profit_pct}%)",
                )
            )

        if abs(today_pct) >= settings.unusual_move_pct:
            arrow = "📈" if today_pct > 0 else "📉"
            alerts.append(
                Alert(
                    sym,
                    "unusual_move",
                    "warn",
                    f"{arrow} <b>{sym}</b> unusual move today: {today_pct:+.2f}%",
                )
            )

        if weight >= settings.max_position_pct:
            alerts.append(
                Alert(
                    sym,
                    "oversize",
                    "warn",
                    f"⚠️ <b>{sym}</b> is {weight:.1f}% of portfolio "
                    f"(≥ {settings.max_position_pct}% cap)",
                )
            )

    return alerts


def format_midday_report(
    account: dict[str, Any],
    positions: list[dict[str, Any]],
    alerts: list[Alert],
    news_by_symbol: dict[str, list[dict[str, Any]]],
) -> str:
    """Compose the daily Telegram report."""
    lines: list[str] = []
    lines.append("📊 <b>Mid-Day Portfolio Report</b>")
    lines.append("")
    pnl_emoji = "🟢" if account["day_pnl"] >= 0 else "🔴"
    lines.append(f"💰 Equity: <b>${account['equity']:,.2f}</b>")
    lines.append(
        f"{pnl_emoji} Day P&L: <b>${account['day_pnl']:+,.2f}</b> "
        f"({account['day_pnl_pct']:+.2f}%)"
    )
    lines.append(f"💵 Cash: ${account['cash']:,.2f}")
    lines.append("")

    if not positions:
        lines.append("<i>No open positions.</i>")
    else:
        lines.append("<b>Positions</b>")
        # Sort by absolute P&L impact
        positions_sorted = sorted(
            positions, key=lambda x: abs(x["unrealized_pl"]), reverse=True
        )
        for p in positions_sorted[:15]:
            emoji = "🟢" if p["unrealized_pl"] >= 0 else "🔴"
            lines.append(
                f"{emoji} <code>{p['symbol']:<6}</code> "
                f"{p['qty']:>6.0f} @ ${p['current_price']:>7.2f}  "
                f"<b>{p['unrealized_plpc']:+.2f}%</b>  "
                f"({p['change_today_pct']:+.2f}% today)"
            )
        lines.append("")

    if alerts:
        lines.append("<b>⚡ Alerts</b>")
        for a in alerts[:10]:
            lines.append(f"• {a.message}")
        lines.append("")

    if news_by_symbol:
        lines.append("<b>📰 News on your tickers</b>")
        for sym, items in list(news_by_symbol.items())[:5]:
            if not items:
                continue
            lines.append(f"<b>{sym}</b>:")
            for n in items[:2]:
                lines.append(f"  • <a href=\"{n['url']}\">{n['headline'][:90]}</a>")
    return "\n".join(lines)
