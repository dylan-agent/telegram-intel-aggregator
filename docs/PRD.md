# PRD — Telegram Intelligence Aggregator

## Objective
Build a production-ready Python service that logs into a Telegram user account, ingests posts from configured broadcast channels, stores canonical events in SQLite, generates contextual summaries with trend memory, extracts tickers, optionally computes FOMO overlap scores, and posts both real-time alerts and twice-daily digests into Discord channel `#telegram` (`1475394449847881881`).

## Requirements
1. Telegram ingestion with user auth/session and broadcast channels.
2. Reporting modes in same Discord channel:
   - Real-time alerts for selected channels.
   - Twice-daily all-channel digest.
3. Contextual summaries using prior report history/trends.
4. Ticker extraction plus optional FOMO overlap scoring adapter.
5. Configurable channels/cadence/targets, retries, idempotency.
6. Deliver runnable code + README + config template + SQLite schema + scheduler examples.

## Non-functional
- Idempotent event processing using unique message keys.
- Retry with exponential backoff for Discord posting.
- Test coverage for ingest→store→summarize→post pipeline.
- Safe handling of secrets via environment variables.
