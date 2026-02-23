"""Shared test fixtures."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

from intel_aggregator.config import AppConfig, DiscordConfig, TelegramConfig
from intel_aggregator.db import Database


@pytest.fixture()
def tmp_db(tmp_path: Path) -> Database:
    """Create a temporary database for testing."""
    db_path = str(tmp_path / "test.db")
    return Database(db_path)


@pytest.fixture()
def sample_config(tmp_path: Path) -> AppConfig:
    """Provide a test config with temp DB path."""
    return AppConfig(
        telegram=TelegramConfig(
            api_id=12345,
            api_hash="testhash",
            session_name="test_session",
        ),
        discord=DiscordConfig(
            webhook_url="https://discord.com/api/webhooks/test/test",
        ),
        db_path=str(tmp_path / "test.db"),
        channels=["test_channel"],
        alert_channels=["test_channel"],
    )
