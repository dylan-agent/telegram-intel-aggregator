-- Telegram Intel Aggregator – SQLite Schema

CREATE TABLE IF NOT EXISTS messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_id      TEXT    NOT NULL,
    message_id      INTEGER NOT NULL,
    channel_name    TEXT,
    sender          TEXT,
    text            TEXT,
    timestamp       TEXT    NOT NULL,  -- ISO-8601
    raw_json        TEXT,
    ingested_at     TEXT    NOT NULL DEFAULT (datetime('now')),
    UNIQUE(channel_id, message_id)
);

CREATE INDEX IF NOT EXISTS idx_messages_channel_ts ON messages(channel_id, timestamp);

CREATE TABLE IF NOT EXISTS tickers (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    message_pk  INTEGER REFERENCES messages(id),
    report_pk   INTEGER REFERENCES reports(id),
    ticker      TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_tickers_ticker ON tickers(ticker);

CREATE TABLE IF NOT EXISTS reports (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    report_type     TEXT    NOT NULL,  -- 'alert' | 'digest'
    content         TEXT    NOT NULL,
    discord_msg_id  TEXT,
    channel_ids     TEXT,              -- JSON array of channel_ids included
    created_at      TEXT    NOT NULL DEFAULT (datetime('now')),
    idempotency_key TEXT    UNIQUE
);

CREATE INDEX IF NOT EXISTS idx_reports_type_created ON reports(report_type, created_at);

CREATE TABLE IF NOT EXISTS job_runs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    job_name        TEXT    NOT NULL,
    run_key         TEXT    NOT NULL,  -- idempotency key e.g. "digest:2024-01-15T08"
    status          TEXT    NOT NULL DEFAULT 'started',  -- started | completed | failed
    started_at      TEXT    NOT NULL DEFAULT (datetime('now')),
    completed_at    TEXT,
    error           TEXT,
    UNIQUE(job_name, run_key)
);
