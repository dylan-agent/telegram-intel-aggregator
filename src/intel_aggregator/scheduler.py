"""APScheduler-based scheduler for twice-daily digests."""

from __future__ import annotations

import asyncio
import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from intel_aggregator.config import AppConfig
from intel_aggregator.pipeline import Pipeline

logger = logging.getLogger(__name__)


def create_scheduler(config: AppConfig, pipeline: Pipeline) -> AsyncIOScheduler:
    """Create and configure the APScheduler instance."""
    scheduler = AsyncIOScheduler()

    async def _digest_job() -> None:
        logger.info("Scheduled digest job triggered")
        try:
            await pipeline.run_digest()
        except Exception:
            logger.exception("Scheduled digest job failed")

    for hour in config.digest_hours:
        scheduler.add_job(
            _digest_job,
            trigger="cron",
            hour=hour,
            minute=0,
            id=f"digest_{hour:02d}",
            replace_existing=True,
        )
        logger.info("Scheduled digest job at %02d:00 UTC", hour)

    return scheduler
