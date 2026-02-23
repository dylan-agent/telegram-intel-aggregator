"""Contextual summarizer — builds summaries using recent messages and trend memory."""

from __future__ import annotations

import json
import logging
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

from intel_aggregator.db import Database
from intel_aggregator.ticker import extract_tickers

logger = logging.getLogger(__name__)


class Summarizer:
    """Builds contextual summaries with trend deltas from prior reports."""

    def __init__(self, db: Database) -> None:
        self.db = db

    # ── Real-time alert summary ─────────────────────────────────────

    def build_alert(self, message: dict[str, Any]) -> str:
        """Build a real-time alert string for a single new message."""
        tickers = extract_tickers(message.get("text", ""))
        ticker_str = ", ".join(f"${t}" for t in tickers) if tickers else "—"

        prior_ctx = self._prior_context_snippet(message.get("channel_id", ""))

        parts = [
            f"🔔 **Alert – {message.get('channel_name', 'Unknown Channel')}**",
            "",
            message.get("text", "")[:1500],
            "",
            f"**Tickers:** {ticker_str}",
        ]
        if prior_ctx:
            parts.extend(["", f"**Recent context:** {prior_ctx}"])
        parts.append(f"\n_Msg {message.get('message_id', '?')} at {message.get('timestamp', '?')}_")
        return "\n".join(parts)

    # ── Digest summary ──────────────────────────────────────────────

    def build_digest(
        self,
        since: str | None = None,
        channel_ids: list[str] | None = None,
    ) -> str:
        """Build a twice-daily digest summarizing all messages in the window."""
        if not since:
            since = (datetime.now(timezone.utc) - timedelta(hours=12)).isoformat(timespec="seconds")

        messages = self.db.get_messages_since(since, channel_ids)
        if not messages:
            return "📋 **Digest** — No new messages in this period."

        # Group by channel
        by_channel: dict[str, list[dict[str, Any]]] = {}
        all_tickers: Counter[str] = Counter()
        for msg in messages:
            ch = msg.get("channel_name") or msg.get("channel_id", "unknown")
            by_channel.setdefault(ch, []).append(msg)
            for t in extract_tickers(msg.get("text", "")):
                all_tickers[t] += 1

        # Trend delta
        trend_section = self._trend_delta(all_tickers)

        parts = [
            f"📋 **Digest — {len(messages)} messages across {len(by_channel)} channels**",
            f"_Period since {since}_",
            "",
        ]

        for ch_name, ch_msgs in sorted(by_channel.items(), key=lambda x: -len(x[1])):
            parts.append(f"**{ch_name}** ({len(ch_msgs)} msgs)")
            # Show first few messages as bullet summaries
            for m in ch_msgs[:5]:
                snippet = (m.get("text", "") or "")[:200]
                if len(m.get("text", "")) > 200:
                    snippet += "…"
                parts.append(f"  • {snippet}")
            if len(ch_msgs) > 5:
                parts.append(f"  _…and {len(ch_msgs) - 5} more_")
            parts.append("")

        # Top tickers
        if all_tickers:
            top = all_tickers.most_common(10)
            parts.append("**Top Tickers:** " + ", ".join(f"${t} ({c})" for t, c in top))
            parts.append("")

        if trend_section:
            parts.append(trend_section)

        return "\n".join(parts)

    # ── Trend helpers ───────────────────────────────────────────────

    def _prior_context_snippet(self, channel_id: str) -> str:
        """Get a brief context line from recent reports mentioning this channel."""
        reports = self.db.get_recent_reports(limit=3)
        for r in reports:
            try:
                ids = json.loads(r.get("channel_ids") or "[]")
            except (json.JSONDecodeError, TypeError):
                ids = []
            if channel_id in ids:
                content = r.get("content", "")
                return content[:150] + ("…" if len(content) > 150 else "")
        return ""

    def _trend_delta(self, current_tickers: Counter[str]) -> str:
        """Compare current ticker counts against the previous digest period."""
        previous_since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat(
            timespec="seconds"
        )
        prev_top = self.db.get_top_tickers(previous_since, limit=20)
        if not prev_top:
            return ""

        prev_counts = dict(prev_top)
        new_tickers = [t for t in current_tickers if t not in prev_counts]
        rising = [
            t for t in current_tickers
            if t in prev_counts and current_tickers[t] > prev_counts[t]
        ]
        falling = [
            t for t, c in prev_counts.items()
            if t not in current_tickers or current_tickers.get(t, 0) < c
        ]

        parts = ["**Trend Delta (vs prior 24h):**"]
        if new_tickers:
            parts.append(f"  🆕 New: {', '.join('$' + t for t in new_tickers[:5])}")
        if rising:
            parts.append(f"  📈 Rising: {', '.join('$' + t for t in rising[:5])}")
        if falling:
            parts.append(f"  📉 Fading: {', '.join('$' + t for t in falling[:5])}")
        return "\n".join(parts) if len(parts) > 1 else ""
