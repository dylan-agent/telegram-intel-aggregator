"""Configuration loader – reads from env vars / .env file."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

logger = logging.getLogger(__name__)

_REQUIRED_TELEGRAM = ("TELEGRAM_API_ID", "TELEGRAM_API_HASH", "TELEGRAM_SESSION_NAME")
_REQUIRED_DISCORD = ("DISCORD_WEBHOOK_URL",)


@dataclass(frozen=True)
class TelegramConfig:
    api_id: int
    api_hash: str
    session_name: str
    phone: str | None = None


@dataclass(frozen=True)
class DiscordConfig:
    webhook_url: str
    channel_id: str = "1475394449847881881"
    username: str = "Telegram Intel"


@dataclass(frozen=True)
class AppConfig:
    telegram: TelegramConfig
    discord: DiscordConfig
    db_path: str = "data/intel.db"
    # Channels to monitor – list of Telegram channel usernames or IDs
    channels: list[str] = field(default_factory=list)
    # Channels that trigger real-time alerts (subset of channels)
    alert_channels: list[str] = field(default_factory=list)
    # Digest schedule: cron hours (UTC) for twice-daily digest
    digest_hours: list[int] = field(default_factory=lambda: [8, 20])
    # Backfill limit per channel
    backfill_limit: int = 100
    log_level: str = "INFO"


def _parse_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(v) for v in parsed]
    except (json.JSONDecodeError, TypeError):
        pass
    return [s.strip() for s in raw.split(",") if s.strip()]


def load_config(env_path: str | Path | None = None) -> AppConfig:
    """Load configuration from environment, optionally loading a .env file first."""
    if env_path:
        load_dotenv(env_path)
    else:
        load_dotenv()

    missing = [k for k in (*_REQUIRED_TELEGRAM, *_REQUIRED_DISCORD) if not os.getenv(k)]
    if missing:
        raise EnvironmentError(f"Missing required env vars: {', '.join(missing)}")

    try:
        api_id = int(os.environ["TELEGRAM_API_ID"])
    except ValueError:
        raise EnvironmentError("TELEGRAM_API_ID must be an integer")

    telegram = TelegramConfig(
        api_id=api_id,
        api_hash=os.environ["TELEGRAM_API_HASH"],
        session_name=os.environ["TELEGRAM_SESSION_NAME"],
        phone=os.getenv("TELEGRAM_PHONE"),
    )
    discord = DiscordConfig(
        webhook_url=os.environ["DISCORD_WEBHOOK_URL"],
        channel_id=os.getenv("DISCORD_CHANNEL_ID", "1475394449847881881"),
        username=os.getenv("DISCORD_USERNAME", "Telegram Intel"),
    )

    try:
        digest_hours = [int(h) for h in _parse_list(os.getenv("DIGEST_HOURS"))] or [8, 20]
    except ValueError:
        raise EnvironmentError("DIGEST_HOURS must be comma-separated integers")

    try:
        backfill_limit = int(os.getenv("BACKFILL_LIMIT", "100"))
    except ValueError:
        raise EnvironmentError("BACKFILL_LIMIT must be an integer")

    return AppConfig(
        telegram=telegram,
        discord=discord,
        db_path=os.getenv("DB_PATH", "data/intel.db"),
        channels=_parse_list(os.getenv("TELEGRAM_CHANNELS")),
        alert_channels=_parse_list(os.getenv("TELEGRAM_ALERT_CHANNELS")),
        digest_hours=digest_hours,
        backfill_limit=backfill_limit,
        log_level=os.getenv("LOG_LEVEL", "INFO"),
    )
