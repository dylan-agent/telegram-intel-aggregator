"""CLI entrypoint for the Telegram Intelligence Aggregator."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys

from intel_aggregator.config import load_config
from intel_aggregator.db import Database
from intel_aggregator.pipeline import Pipeline
from intel_aggregator.scheduler import create_scheduler
from intel_aggregator.telegram_ingest import TelegramIngestor


def _setup_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


async def _run_live(env_file: str | None) -> None:
    """Start live listener with real-time alerts and scheduled digests."""
    config = load_config(env_file)
    _setup_logging(config.log_level)
    db = Database(config.db_path)
    pipeline = Pipeline(config, db)
    ingestor = TelegramIngestor(config, db)

    # Wire up the pipeline as the live message handler
    def on_message(msg: dict) -> None:
        asyncio.get_running_loop().create_task(pipeline.handle_new_message(msg))

    ingestor.set_message_callback(on_message)

    # Start scheduler for digests
    scheduler = create_scheduler(config, pipeline)
    scheduler.start()

    try:
        await ingestor.start()
        await ingestor.backfill()
        pipeline.process_stored_messages()
        await ingestor.listen()
    finally:
        scheduler.shutdown(wait=False)
        await ingestor.stop()
        db.close()


async def _run_digest_once(env_file: str | None, since: str | None) -> None:
    """Run a single digest immediately."""
    config = load_config(env_file)
    _setup_logging(config.log_level)
    db = Database(config.db_path)
    pipeline = Pipeline(config, db)

    try:
        pipeline.process_stored_messages()
        posted = await pipeline.run_digest(since=since)
        print("Digest posted." if posted else "Digest already posted for this window.")
    finally:
        db.close()


async def _run_backfill(env_file: str | None, limit: int) -> None:
    """Backfill historical messages from configured channels."""
    config = load_config(env_file)
    _setup_logging(config.log_level)
    db = Database(config.db_path)
    pipeline = Pipeline(config, db)
    ingestor = TelegramIngestor(config, db)

    try:
        await ingestor.start()
        stored = await ingestor.backfill(limit=limit)
        tickers = pipeline.process_stored_messages()
        print(f"Backfill complete: {stored} messages stored, {tickers} tickers extracted.")
    finally:
        await ingestor.stop()
        db.close()


def cli() -> None:
    parser = argparse.ArgumentParser(
        prog="intel-aggregator",
        description="Telegram Intelligence Aggregator",
    )
    parser.add_argument("--env-file", default=None, help="Path to .env file")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("run-live", help="Start live listener + scheduled digests")

    digest_p = sub.add_parser("run-digest-once", help="Run a single digest now")
    digest_p.add_argument("--since", default=None, help="ISO timestamp for digest window start")

    backfill_p = sub.add_parser("backfill", help="Backfill historical messages")
    backfill_p.add_argument("--limit", type=int, default=100, help="Messages per channel")

    args = parser.parse_args()

    if args.command == "run-live":
        asyncio.run(_run_live(args.env_file))
    elif args.command == "run-digest-once":
        asyncio.run(_run_digest_once(args.env_file, args.since))
    elif args.command == "backfill":
        asyncio.run(_run_backfill(args.env_file, args.limit))


if __name__ == "__main__":
    cli()
