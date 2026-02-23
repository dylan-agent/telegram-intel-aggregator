"""Discord webhook client with exponential-backoff retries and idempotency."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import aiohttp

from intel_aggregator.config import DiscordConfig

logger = logging.getLogger(__name__)

_MAX_RETRIES = 5
_BASE_DELAY = 1.0  # seconds
_MAX_CONTENT_LEN = 2000  # Discord message limit


class DiscordClient:
    """Posts messages to a Discord webhook with retry logic."""

    def __init__(self, config: DiscordConfig) -> None:
        self.webhook_url = config.webhook_url
        self.username = config.username

    async def post(
        self,
        content: str,
        *,
        retries: int = _MAX_RETRIES,
        idempotency_key: str | None = None,
    ) -> dict[str, Any] | None:
        """Post a message to the Discord webhook. Returns response JSON on success."""
        # Truncate if over limit
        if len(content) > _MAX_CONTENT_LEN:
            content = content[: _MAX_CONTENT_LEN - 20] + "\n…(truncated)"

        payload: dict[str, Any] = {
            "content": content,
            "username": self.username,
        }

        headers: dict[str, str] = {}
        if idempotency_key:
            headers["X-Idempotency-Key"] = idempotency_key

        for attempt in range(1, retries + 1):
            try:
                async with aiohttp.ClientSession() as session:
                    async with session.post(
                        self.webhook_url,
                        json=payload,
                        headers=headers,
                        params={"wait": "true"},
                    ) as resp:
                        if resp.status == 204:
                            logger.info("Discord post succeeded (204)")
                            return {}
                        if resp.status in (200, 201):
                            data = await resp.json()
                            logger.info("Discord post succeeded: msg_id=%s", data.get("id"))
                            return data
                        if resp.status == 429:
                            try:
                                retry_after = (await resp.json()).get("retry_after", _BASE_DELAY)
                            except Exception:
                                retry_after = _BASE_DELAY
                            logger.warning("Rate limited, waiting %.1fs", retry_after)
                            await asyncio.sleep(float(retry_after))
                            continue
                        body = await resp.text()
                        logger.error("Discord post failed (%d): %s", resp.status, body[:300])
            except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
                logger.warning("Discord post attempt %d failed: %s", attempt, exc)

            if attempt < retries:
                delay = _BASE_DELAY * (2 ** (attempt - 1))
                logger.info("Retrying in %.1fs (attempt %d/%d)", delay, attempt, retries)
                await asyncio.sleep(delay)

        logger.error("Discord post exhausted %d retries", retries)
        return None
