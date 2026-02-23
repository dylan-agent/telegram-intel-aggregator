"""Telegram ingestion – Telethon client wrapper for backfill and live events."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any, Callable

from telethon import TelegramClient, events
from telethon.tl.types import Channel

from intel_aggregator.config import AppConfig
from intel_aggregator.db import Database

logger = logging.getLogger(__name__)


def _msg_to_dict(msg: Any, channel_name: str | None = None) -> dict[str, Any]:
    """Normalize a Telethon message to a storage-ready dict."""
    return {
        "channel_id": str(msg.chat_id),
        "message_id": msg.id,
        "channel_name": channel_name or "",
        "sender": str(getattr(msg.sender_id, "__str__", lambda: msg.sender_id)())
        if msg.sender_id
        else None,
        "text": msg.text or "",
        "timestamp": (msg.date or datetime.now(timezone.utc)).isoformat(timespec="seconds"),
        "raw_json": json.dumps(
            {"id": msg.id, "chat_id": str(msg.chat_id), "text": msg.text or ""},
            default=str,
        ),
    }


class TelegramIngestor:
    """Manages Telethon client lifecycle and channel ingestion."""

    def __init__(self, config: AppConfig, db: Database) -> None:
        self.config = config
        self.db = db
        tc = config.telegram
        self.client = TelegramClient(tc.session_name, tc.api_id, tc.api_hash)
        self._on_new_message: Callable[[dict[str, Any]], None] | None = None

    async def start(self) -> None:
        await self.client.start(phone=self.config.telegram.phone)
        logger.info("Telegram client started")

    async def stop(self) -> None:
        await self.client.disconnect()
        logger.info("Telegram client disconnected")

    # ── Backfill ────────────────────────────────────────────────────

    async def backfill(self, limit: int | None = None) -> int:
        """Fetch historical messages from all configured channels. Returns count stored."""
        limit = limit or self.config.backfill_limit
        stored = 0
        for ch_ref in self.config.channels:
            try:
                entity = await self.client.get_entity(ch_ref)
                ch_name = getattr(entity, "title", ch_ref)
                async for msg in self.client.iter_messages(entity, limit=limit):
                    if not msg.text:
                        continue
                    data = _msg_to_dict(msg, channel_name=ch_name)
                    row_id = self.db.upsert_message(**data)
                    if row_id is not None:
                        stored += 1
                logger.info("Backfilled %s from %s", stored, ch_name)
            except Exception:
                logger.exception("Failed to backfill channel %s", ch_ref)
        return stored

    # ── Live listener ───────────────────────────────────────────────

    def set_message_callback(self, callback: Callable[[dict[str, Any]], None]) -> None:
        """Register a callback invoked for each new stored message."""
        self._on_new_message = callback

    async def listen(self) -> None:
        """Register live event handler and run until disconnected."""
        channel_ids: list[int | str] = []
        for ch_ref in self.config.channels:
            try:
                entity = await self.client.get_entity(ch_ref)
                channel_ids.append(entity.id if isinstance(entity, Channel) else ch_ref)
            except Exception:
                logger.warning("Could not resolve channel %s for live listening", ch_ref)
                channel_ids.append(ch_ref)

        @self.client.on(events.NewMessage(chats=channel_ids or None))
        async def handler(event: events.NewMessage.Event) -> None:
            msg = event.message
            if not msg.text:
                return
            ch_name = ""
            try:
                chat = await event.get_chat()
                ch_name = getattr(chat, "title", "")
            except Exception:
                pass
            data = _msg_to_dict(msg, channel_name=ch_name)
            row_id = self.db.upsert_message(**data)
            if row_id is not None:
                logger.info("Stored live message %s/%s", data["channel_id"], msg.id)
                if self._on_new_message:
                    self._on_new_message(data)

        logger.info("Listening for live messages on %d channels", len(channel_ids))
        await self.client.run_until_disconnected()
