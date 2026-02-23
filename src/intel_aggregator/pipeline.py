"""End-to-end pipeline orchestrator."""

from __future__ import annotations

import asyncio
import hashlib
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from intel_aggregator.config import AppConfig
from intel_aggregator.db import Database
from intel_aggregator.discord_client import DiscordClient
from intel_aggregator.fomo import FOMOScorer
from intel_aggregator.summarizer import Summarizer
from intel_aggregator.ticker import extract_tickers

logger = logging.getLogger(__name__)


def _idem_key(*parts: str) -> str:
    raw = "|".join(parts)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


class Pipeline:
    """Orchestrates ingest → store → summarize → post."""

    def __init__(self, config: AppConfig, db: Database) -> None:
        self.config = config
        self.db = db
        self.discord = DiscordClient(config.discord)
        self.summarizer = Summarizer(db)
        self.fomo = FOMOScorer(db)

    # ── Alert path (real-time) ──────────────────────────────────────

    async def handle_new_message(self, message: dict[str, Any]) -> None:
        """Called when a new message arrives from a live listener."""
        channel_id = message.get("channel_id", "")

        # Extract and store tickers
        tickers = extract_tickers(message.get("text", ""))
        if tickers:
            # Look up the message PK
            rows = self.db.conn.execute(
                "SELECT id FROM messages WHERE channel_id = ? AND message_id = ?",
                (channel_id, message.get("message_id")),
            ).fetchall()
            if rows:
                self.db.insert_tickers(tickers, message_pk=rows[0]["id"])

        # Only alert for configured alert channels
        if not self._is_alert_channel(channel_id, message.get("channel_name", "")):
            logger.debug("Channel %s not in alert list, skipping alert", channel_id)
            return

        idem = _idem_key("alert", channel_id, str(message.get("message_id", "")))
        summary = self.summarizer.build_alert(message)

        result = await self.discord.post(summary, idempotency_key=idem)
        discord_msg_id = (result or {}).get("id")
        self.db.insert_report(
            report_type="alert",
            content=summary,
            idempotency_key=idem,
            discord_msg_id=discord_msg_id,
            channel_ids=[channel_id],
        )

    # ── Digest path (scheduled) ─────────────────────────────────────

    async def run_digest(self, since: str | None = None) -> bool:
        """Build and post a digest. Returns True if posted."""
        now = datetime.now(timezone.utc)
        run_key = f"digest:{now.strftime('%Y-%m-%dT%H')}"

        job_id = self.db.start_job_run("digest", run_key)
        if job_id is None:
            logger.info("Digest already run for %s", run_key)
            return False

        try:
            if not since:
                since = (now - timedelta(hours=12)).isoformat(timespec="seconds")

            summary = self.summarizer.build_digest(since=since)

            # Append FOMO scores if available
            fomo_block = self.fomo.format_scores()
            if fomo_block:
                summary += "\n\n" + fomo_block

            idem = _idem_key("digest", run_key)
            result = await self.discord.post(summary, idempotency_key=idem)
            discord_msg_id = (result or {}).get("id")

            self.db.insert_report(
                report_type="digest",
                content=summary,
                idempotency_key=idem,
                discord_msg_id=discord_msg_id,
            )
            self.db.complete_job_run(job_id, status="completed")
            logger.info("Digest posted successfully")
            return True

        except Exception as exc:
            self.db.complete_job_run(job_id, status="failed", error=str(exc))
            logger.exception("Digest failed")
            raise

    # ── Process stored messages (ticker extraction for backfill) ────

    def process_stored_messages(self, since: str | None = None) -> int:
        """Extract tickers from messages that haven't been processed yet."""
        if not since:
            since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat(timespec="seconds")

        messages = self.db.get_messages_since(since)
        count = 0
        for msg in messages:
            tickers = extract_tickers(msg.get("text", ""))
            if tickers:
                # Check if tickers already stored for this message
                existing = self.db.conn.execute(
                    "SELECT COUNT(*) as cnt FROM tickers WHERE message_pk = ?",
                    (msg["id"],),
                ).fetchone()
                if existing["cnt"] == 0:
                    self.db.insert_tickers(tickers, message_pk=msg["id"])
                    count += len(tickers)
        return count

    def _is_alert_channel(self, channel_id: str, channel_name: str) -> bool:
        """Check if a channel is in the alert list (by ID or name)."""
        if not self.config.alert_channels:
            return False
        return channel_id in self.config.alert_channels or channel_name in self.config.alert_channels
