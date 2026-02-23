# Architecture

## Components
- `config.py`: Load env/config and validate required keys.
- `db.py`: SQLite connection, schema bootstrap, repositories.
- `telegram_ingest.py`: Telethon client wrapper for bootstrap fetch + live events.
- `ticker.py`: Ticker extraction from text.
- `fomo.py`: Optional overlap scoring adapter (pluggable heuristic default).
- `summarizer.py`: Contextual summarization using recent history and trend deltas.
- `discord_client.py`: Webhook post with retries and idempotency tags.
- `pipeline.py`: End-to-end orchestrator.
- `scheduler.py`: APScheduler jobs for twice-daily digest.
- `main.py`: CLI entrypoint (`run-live`, `run-digest-once`, `backfill`).

## Data model
- `messages`: canonical telegram message records with unique(channel_id,message_id).
- `reports`: posted report history for trend/context.
- `tickers`: extracted ticker entities by message/report.
- `job_runs`: idempotent scheduler execution ledger.

## Flow
1. Ingest message from Telethon event or periodic backfill.
2. Normalize + store if new.
3. Extract tickers + persist.
4. Build summary with prior report context.
5. Post alert/digest to Discord with retry.
6. Persist report metadata for trend memory.
