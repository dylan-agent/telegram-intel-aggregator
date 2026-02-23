# Telegram Intelligence Aggregator

Production-ready Python service that ingests Telegram broadcast channels, extracts tickers, generates contextual summaries with trend memory, and posts real-time alerts and twice-daily digests to Discord.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Copy and fill in the config template:

```bash
cp .env.example .env
# Edit .env with your Telegram API credentials and Discord webhook
```

## Configuration

| Variable | Required | Description |
|---|---|---|
| `TELEGRAM_API_ID` | Yes | Telegram API ID from my.telegram.org |
| `TELEGRAM_API_HASH` | Yes | Telegram API hash |
| `TELEGRAM_SESSION_NAME` | Yes | Telethon session file name |
| `TELEGRAM_PHONE` | No | Phone number for auth prompt |
| `TELEGRAM_CHANNELS` | No | Comma-separated channel usernames/IDs |
| `TELEGRAM_ALERT_CHANNELS` | No | Channels triggering real-time alerts |
| `DISCORD_WEBHOOK_URL` | Yes | Discord webhook URL |
| `DISCORD_CHANNEL_ID` | No | Discord channel ID (default: `1475394449847881881`) |
| `DB_PATH` | No | SQLite database path (default: `data/intel.db`) |
| `DIGEST_HOURS` | No | UTC hours for digest (default: `8,20`) |
| `BACKFILL_LIMIT` | No | Messages per channel for backfill (default: `100`) |
| `LOG_LEVEL` | No | Logging level (default: `INFO`) |

## Usage

### Live mode (listener + scheduled digests)

```bash
intel-aggregator run-live
```

### One-off digest

```bash
intel-aggregator run-digest-once
intel-aggregator run-digest-once --since 2024-01-15T08:00:00
```

### Backfill historical messages

```bash
intel-aggregator backfill --limit 200
```

## Scheduler Examples

- **Cron**: See `scripts/cron_digest.sh`
- **Systemd**: See `scripts/systemd_example.service`
- **Built-in**: `run-live` mode includes APScheduler for automatic twice-daily digests

## Architecture

```
Telegram Channels
       │
       ▼
  TelegramIngestor (Telethon)
       │
       ▼
  SQLite (messages, tickers, reports, job_runs)
       │
       ├─► Summarizer (contextual + trend delta)
       │       │
       │       ▼
       │   Pipeline ──► DiscordClient (webhook + retries)
       │
       └─► FOMOScorer (optional overlap heuristic)
```

## Testing

```bash
pytest
pytest --cov=intel_aggregator
```

## Schema

See `schema.sql` for the full database schema. Tables:

- `messages` — canonical Telegram message records with `UNIQUE(channel_id, message_id)`
- `tickers` — extracted ticker entities per message/report
- `reports` — posted report history for trend/context memory
- `job_runs` — idempotent scheduler execution ledger
