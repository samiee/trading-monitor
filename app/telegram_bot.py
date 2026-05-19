"""Telegram message sender."""
from __future__ import annotations

import logging

import httpx

from .config import settings

log = logging.getLogger(__name__)

BASE_URL = f"https://api.telegram.org/bot{settings.telegram_bot_token}"


async def send_message(text: str, parse_mode: str = "HTML") -> bool:
    """Send a message to the configured chat. Returns True on success."""
    async with httpx.AsyncClient(timeout=15.0) as client:
        try:
            r = await client.post(
                f"{BASE_URL}/sendMessage",
                json={
                    "chat_id": settings.telegram_chat_id,
                    "text": text[:4000],  # Telegram limit is 4096
                    "parse_mode": parse_mode,
                    "disable_web_page_preview": True,
                },
            )
            if r.status_code != 200:
                log.error("Telegram error %s: %s", r.status_code, r.text)
                return False
            return True
        except Exception as e:
            log.exception("Telegram send failed: %s", e)
            return False
