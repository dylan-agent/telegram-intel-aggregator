# Implementation Plan

1. Scaffold Python package and dependency manifests.
2. Implement SQLite schema + repository layer with idempotency guarantees.
3. Implement Telegram ingestion service (Telethon session auth, channel filtering, backfill).
4. Implement summarization, trend/context memory, and ticker extraction.
5. Implement optional FOMO overlap adapter.
6. Implement Discord posting with retry and delivery ledger.
7. Implement scheduler for twice-daily digest + CLI entrypoints.
8. Add config template, README, and scheduler examples.
9. Add tests validating ingest->store->summarize->post path.
10. Run acceptance check and final code review.
