"""Tests for the ingest → store → summarize → post pipeline."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import pytest

from intel_aggregator.config import AppConfig, DiscordConfig, TelegramConfig
from intel_aggregator.db import Database
from intel_aggregator.discord_client import DiscordClient
from intel_aggregator.fomo import FOMOScorer
from intel_aggregator.pipeline import Pipeline
from intel_aggregator.summarizer import Summarizer
from intel_aggregator.ticker import extract_tickers


# ── Ticker extraction ──────────────────────────────────────────────


class TestTickerExtraction:
    def test_cashtag(self):
        assert extract_tickers("Buy $BTC now") == ["BTC"]

    def test_multiple_cashtags(self):
        result = extract_tickers("$BTC and $ETH are pumping")
        assert "BTC" in result
        assert "ETH" in result

    def test_bare_ticker(self):
        result = extract_tickers("AAPL is looking good")
        assert "AAPL" in result

    def test_stop_words_excluded(self):
        result = extract_tickers("THE QUICK FOX AND THE DOG")
        assert "THE" not in result
        assert "AND" not in result
        assert "FOX" in result
        assert "DOG" in result

    def test_dedup(self):
        result = extract_tickers("$BTC BTC $BTC")
        assert result.count("BTC") == 1

    def test_empty(self):
        assert extract_tickers("no tickers here at all") == []


# ── Database layer ──────────────────────────────────────────────────


class TestDatabase:
    def test_upsert_message_new(self, tmp_db: Database):
        row_id = tmp_db.upsert_message(
            channel_id="ch1",
            message_id=1,
            text="hello",
            timestamp="2024-01-01T00:00:00",
        )
        assert row_id is not None

    def test_upsert_message_duplicate(self, tmp_db: Database):
        tmp_db.upsert_message(
            channel_id="ch1", message_id=1, text="hello", timestamp="2024-01-01T00:00:00"
        )
        dup = tmp_db.upsert_message(
            channel_id="ch1", message_id=1, text="hello again", timestamp="2024-01-01T00:00:01"
        )
        assert dup is None

    def test_get_messages_since(self, tmp_db: Database):
        tmp_db.upsert_message(
            channel_id="ch1", message_id=1, text="old", timestamp="2024-01-01T00:00:00"
        )
        tmp_db.upsert_message(
            channel_id="ch1", message_id=2, text="new", timestamp="2024-06-01T00:00:00"
        )
        msgs = tmp_db.get_messages_since("2024-03-01T00:00:00")
        assert len(msgs) == 1
        assert msgs[0]["text"] == "new"

    def test_insert_tickers(self, tmp_db: Database):
        row_id = tmp_db.upsert_message(
            channel_id="ch1", message_id=1, text="$BTC", timestamp="2024-01-01T00:00:00"
        )
        tmp_db.insert_tickers(["BTC", "ETH"], message_pk=row_id)
        top = tmp_db.get_top_tickers("2023-01-01T00:00:00")
        tickers = [t for t, _ in top]
        assert "BTC" in tickers
        assert "ETH" in tickers

    def test_insert_report_idempotent(self, tmp_db: Database):
        r1 = tmp_db.insert_report("alert", "test", "key1")
        r2 = tmp_db.insert_report("alert", "test2", "key1")
        assert r1 is not None
        assert r2 is None

    def test_job_run_idempotent(self, tmp_db: Database):
        j1 = tmp_db.start_job_run("digest", "2024-01-01T08")
        j2 = tmp_db.start_job_run("digest", "2024-01-01T08")
        assert j1 is not None
        assert j2 is None


# ── Summarizer ──────────────────────────────────────────────────────


class TestSummarizer:
    def test_build_alert(self, tmp_db: Database):
        s = Summarizer(tmp_db)
        alert = s.build_alert({
            "channel_name": "TestChannel",
            "channel_id": "ch1",
            "message_id": 42,
            "text": "Big news about $BTC breaking $100k!",
            "timestamp": "2024-01-01T12:00:00",
        })
        assert "Alert" in alert
        assert "TestChannel" in alert
        assert "$BTC" in alert

    def test_build_digest_no_messages(self, tmp_db: Database):
        s = Summarizer(tmp_db)
        digest = s.build_digest(since="2099-01-01T00:00:00")
        assert "No new messages" in digest

    def test_build_digest_with_messages(self, tmp_db: Database):
        tmp_db.upsert_message(
            channel_id="ch1",
            message_id=1,
            channel_name="Alpha",
            text="$BTC breaking out",
            timestamp="2024-06-01T00:00:00",
        )
        tmp_db.upsert_message(
            channel_id="ch2",
            message_id=1,
            channel_name="Beta",
            text="$ETH looking strong $SOL too",
            timestamp="2024-06-01T01:00:00",
        )
        s = Summarizer(tmp_db)
        digest = s.build_digest(since="2024-05-01T00:00:00")
        assert "2 messages" in digest
        assert "Alpha" in digest
        assert "Beta" in digest
        assert "$BTC" in digest


# ── FOMO Scorer ─────────────────────────────────────────────────────


class TestFOMOScorer:
    def test_empty_scores(self, tmp_db: Database):
        scorer = FOMOScorer(tmp_db)
        scores = scorer.score()
        assert scores == []

    def test_score_with_data(self, tmp_db: Database):
        # Insert messages from different channels with same tickers
        for ch_id, ch_name in [("ch1", "Alpha"), ("ch2", "Beta")]:
            row_id = tmp_db.upsert_message(
                channel_id=ch_id,
                message_id=1,
                channel_name=ch_name,
                text="$BTC",
                timestamp=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            )
            tmp_db.insert_tickers(["BTC"], message_pk=row_id)

        scorer = FOMOScorer(tmp_db, window_hours=1)
        scores = scorer.score()
        assert len(scores) == 1
        assert scores[0].ticker == "BTC"
        assert scores[0].channel_count == 2

    def test_format_scores(self, tmp_db: Database):
        scorer = FOMOScorer(tmp_db)
        assert scorer.format_scores() == ""


# ── Pipeline integration ────────────────────────────────────────────


class TestPipeline:
    @pytest.fixture()
    def pipeline(self, sample_config: AppConfig, tmp_path):
        db = Database(str(tmp_path / "test.db"))
        return Pipeline(sample_config, db)

    @pytest.mark.asyncio
    async def test_handle_new_message_alert_channel(self, pipeline: Pipeline):
        """Test full alert path: ingest → store → summarize → post."""
        # Store a message first
        msg_data = {
            "channel_id": "test_channel",
            "channel_name": "test_channel",
            "message_id": 100,
            "text": "Breaking: $BTC hits all time high!",
            "timestamp": "2024-06-15T10:00:00",
        }
        pipeline.db.upsert_message(**{k: v for k, v in msg_data.items() if k != "channel_name"}, channel_name="test_channel")

        # Mock the discord post
        with patch.object(pipeline.discord, "post", new_callable=AsyncMock) as mock_post:
            mock_post.return_value = {"id": "discord_msg_123"}
            await pipeline.handle_new_message(msg_data)

            mock_post.assert_called_once()
            call_args = mock_post.call_args
            content = call_args[0][0]
            assert "Alert" in content
            assert "BTC" in content

        # Check report was stored
        reports = pipeline.db.get_recent_reports("alert")
        assert len(reports) == 1
        assert "BTC" in reports[0]["content"]

    @pytest.mark.asyncio
    async def test_handle_new_message_non_alert_channel(self, pipeline: Pipeline):
        """Non-alert channel messages should not trigger Discord posts."""
        msg_data = {
            "channel_id": "other_channel",
            "channel_name": "OtherChannel",
            "message_id": 200,
            "text": "$ETH update",
            "timestamp": "2024-06-15T10:00:00",
        }
        pipeline.db.upsert_message(
            channel_id="other_channel", message_id=200,
            text="$ETH update", timestamp="2024-06-15T10:00:00",
        )

        with patch.object(pipeline.discord, "post", new_callable=AsyncMock) as mock_post:
            await pipeline.handle_new_message(msg_data)
            mock_post.assert_not_called()

    @pytest.mark.asyncio
    async def test_run_digest(self, pipeline: Pipeline):
        """Test digest path: summarize stored messages → post."""
        # Store some messages
        pipeline.db.upsert_message(
            channel_id="ch1", message_id=1, channel_name="Alpha",
            text="$BTC pump", timestamp="2024-06-01T00:00:00",
        )
        pipeline.db.upsert_message(
            channel_id="ch2", message_id=1, channel_name="Beta",
            text="$ETH rally", timestamp="2024-06-01T01:00:00",
        )

        with patch.object(pipeline.discord, "post", new_callable=AsyncMock) as mock_post:
            mock_post.return_value = {"id": "digest_msg_456"}
            posted = await pipeline.run_digest(since="2024-05-01T00:00:00")

        assert posted is True
        mock_post.assert_called_once()
        content = mock_post.call_args[0][0]
        assert "Digest" in content

        # Check report stored
        reports = pipeline.db.get_recent_reports("digest")
        assert len(reports) == 1

    @pytest.mark.asyncio
    async def test_digest_idempotent(self, pipeline: Pipeline):
        """Running digest twice in the same hour should be idempotent."""
        with patch.object(pipeline.discord, "post", new_callable=AsyncMock) as mock_post:
            mock_post.return_value = {"id": "123"}
            first = await pipeline.run_digest(since="2024-01-01T00:00:00")
            second = await pipeline.run_digest(since="2024-01-01T00:00:00")

        assert first is True
        assert second is False
        assert mock_post.call_count == 1

    def test_process_stored_messages(self, pipeline: Pipeline):
        """Test ticker extraction from stored messages."""
        pipeline.db.upsert_message(
            channel_id="ch1", message_id=1, text="$BTC $ETH looking good",
            timestamp="2024-06-01T00:00:00",
        )
        count = pipeline.process_stored_messages(since="2024-01-01T00:00:00")
        assert count == 2  # BTC + ETH

        # Running again should not re-extract
        count2 = pipeline.process_stored_messages(since="2024-01-01T00:00:00")
        assert count2 == 0


# ── Discord client ──────────────────────────────────────────────────


class TestDiscordClient:
    @staticmethod
    def _mock_session(response_data: dict):
        """Build a mock aiohttp session whose .post() returns an async CM."""
        from unittest.mock import MagicMock

        mock_response = MagicMock()
        mock_response.status = 200
        mock_response.json = AsyncMock(return_value=response_data)

        # session.post() must return an async context manager (not a coroutine)
        mock_cm = MagicMock()
        mock_cm.__aenter__ = AsyncMock(return_value=mock_response)
        mock_cm.__aexit__ = AsyncMock(return_value=False)

        mock_session = MagicMock()
        mock_session.post = MagicMock(return_value=mock_cm)
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)
        return mock_session

    @pytest.mark.asyncio
    async def test_post_success(self):
        """Test successful Discord post with mocked HTTP."""
        config = DiscordConfig(webhook_url="https://discord.com/api/webhooks/test/test")
        client = DiscordClient(config)
        mock_session = self._mock_session({"id": "msg_123"})

        with patch("intel_aggregator.discord_client.aiohttp.ClientSession", return_value=mock_session):
            result = await client.post("test message", retries=1)

        assert result == {"id": "msg_123"}

    @pytest.mark.asyncio
    async def test_truncation(self):
        """Messages over 2000 chars should be truncated."""
        config = DiscordConfig(webhook_url="https://discord.com/api/webhooks/test/test")
        client = DiscordClient(config)
        mock_session = self._mock_session({"id": "msg_123"})

        with patch("intel_aggregator.discord_client.aiohttp.ClientSession", return_value=mock_session):
            await client.post("x" * 3000, retries=1)

        posted_payload = mock_session.post.call_args[1]["json"]
        assert len(posted_payload["content"]) <= 2000


# ── Config ──────────────────────────────────────────────────────────


class TestConfig:
    def test_parse_list_comma(self):
        from intel_aggregator.config import _parse_list
        assert _parse_list("a,b,c") == ["a", "b", "c"]

    def test_parse_list_json(self):
        from intel_aggregator.config import _parse_list
        assert _parse_list('["x","y"]') == ["x", "y"]

    def test_parse_list_empty(self):
        from intel_aggregator.config import _parse_list
        assert _parse_list("") == []
        assert _parse_list(None) == []

    def test_load_config_missing_vars(self):
        from intel_aggregator.config import load_config
        import os

        # Clear any existing env vars
        for key in ("TELEGRAM_API_ID", "TELEGRAM_API_HASH", "TELEGRAM_SESSION_NAME", "DISCORD_WEBHOOK_URL"):
            os.environ.pop(key, None)

        with pytest.raises(EnvironmentError, match="Missing required env vars"):
            load_config(env_path="/dev/null")
