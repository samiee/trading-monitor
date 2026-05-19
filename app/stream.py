"""Real-time stock stream — alerts on unusual moves for held positions."""
from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from datetime import datetime, timezone

from alpaca.data.live import StockDataStream

from .alpaca_client import alpaca
from .config import settings
from .telegram_bot import send_message

log = logging.getLogger(__name__)


class LiveMonitor:
    """Subscribes to bars for held positions and fires alerts on big moves."""

    def __init__(self) -> None:
        self.stream: StockDataStream | None = None
        self.task: asyncio.Task | None = None
        self.session_open: dict[str, float] = {}
        self.last_alert: dict[str, datetime] = defaultdict(
            lambda: datetime.min.replace(tzinfo=timezone.utc)
        )
        self.alert_cooldown_sec = 600  # 10 min per symbol

    async def _on_bar(self, bar) -> None:
        sym = bar.symbol
        price = bar.close
        open_price = self.session_open.get(sym)
        if open_price is None:
            self.session_open[sym] = price
            return

        change_pct = (price - open_price) / open_price * 100
        if abs(change_pct) < settings.unusual_move_pct:
            return

        now = datetime.now(timezone.utc)
        if (now - self.last_alert[sym]).total_seconds() < self.alert_cooldown_sec:
            return
        self.last_alert[sym] = now

        arrow = "📈" if change_pct > 0 else "📉"
        msg = (
            f"{arrow} <b>Real-time alert: {sym}</b>\n"
            f"Price: ${price:.2f}\n"
            f"Session move: {change_pct:+.2f}%"
        )
        await send_message(msg)

    async def start(self) -> None:
        """Start streaming bars for current positions."""
        positions = alpaca.get_positions()
        symbols = [p["symbol"] for p in positions]
        if not symbols:
            log.info("No positions to stream.")
            return

        self.stream = StockDataStream(
            api_key=settings.alpaca_api_key,
            secret_key=settings.alpaca_secret_key,
        )
        self.stream.subscribe_bars(self._on_bar, *symbols)

        log.info("Starting stream for: %s", symbols)
        self.task = asyncio.create_task(self.stream._run_forever())

    async def stop(self) -> None:
        if self.stream:
            await self.stream.close()
        if self.task:
            self.task.cancel()


monitor = LiveMonitor()
