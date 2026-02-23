"""Optional FOMO overlap scoring adapter.

Provides a pluggable heuristic that scores how many configured channels
are mentioning the same tickers in a time window — a proxy for "FOMO"
or herding behaviour across broadcast channels.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from intel_aggregator.db import Database

logger = logging.getLogger(__name__)


@dataclass
class FOMOScore:
    ticker: str
    mention_count: int
    channel_count: int
    score: float  # 0.0–1.0 normalized


class FOMOScorer:
    """Default heuristic FOMO scorer. Can be replaced with a custom adapter."""

    def __init__(self, db: Database, window_hours: int = 12) -> None:
        self.db = db
        self.window_hours = window_hours

    def score(self, top_n: int = 10) -> list[FOMOScore]:
        """Compute FOMO overlap scores for tickers in the recent window."""
        since = (datetime.now(timezone.utc) - timedelta(hours=self.window_hours)).isoformat(
            timespec="seconds"
        )
        rows = self.db.conn.execute(
            """
            SELECT t.ticker,
                   COUNT(*)                       AS mention_count,
                   COUNT(DISTINCT m.channel_id)    AS channel_count
            FROM tickers t
            JOIN messages m ON t.message_pk = m.id
            WHERE m.timestamp >= ?
            GROUP BY t.ticker
            ORDER BY channel_count DESC, mention_count DESC
            LIMIT ?
            """,
            (since, top_n),
        ).fetchall()

        if not rows:
            return []

        max_channels = max(r["channel_count"] for r in rows)
        return [
            FOMOScore(
                ticker=r["ticker"],
                mention_count=r["mention_count"],
                channel_count=r["channel_count"],
                score=round(r["channel_count"] / max(max_channels, 1), 2),
            )
            for r in rows
        ]

    def format_scores(self, scores: list[FOMOScore] | None = None) -> str:
        """Format FOMO scores as a readable block for inclusion in reports."""
        scores = scores or self.score()
        if not scores:
            return ""
        lines = ["**FOMO Overlap Scores:**"]
        for s in scores:
            bar = "█" * int(s.score * 10) + "░" * (10 - int(s.score * 10))
            lines.append(f"`{s.ticker:>6}` {bar} {s.score:.0%} ({s.channel_count}ch/{s.mention_count}m)")
        return "\n".join(lines)
