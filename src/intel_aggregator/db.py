"""SQLite database layer – schema bootstrap and repository helpers."""

from __future__ import annotations

import json
import logging
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Generator

logger = logging.getLogger(__name__)

_SCHEMA_PATH = Path(__file__).resolve().parent.parent.parent / "schema.sql"


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    """Thin wrapper around a SQLite connection with repo methods."""

    def __init__(self, db_path: str = "data/intel.db") -> None:
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self._bootstrap()

    def _bootstrap(self) -> None:
        schema_sql = _SCHEMA_PATH.read_text()
        self.conn.executescript(schema_sql)
        logger.info("Database schema bootstrapped at %s", self.db_path)

    @contextmanager
    def transaction(self) -> Generator[sqlite3.Cursor, None, None]:
        cur = self.conn.cursor()
        try:
            yield cur
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

    def close(self) -> None:
        self.conn.close()

    # ── Message repository ──────────────────────────────────────────

    def upsert_message(
        self,
        channel_id: str,
        message_id: int,
        text: str | None,
        timestamp: str,
        channel_name: str | None = None,
        sender: str | None = None,
        raw_json: str | None = None,
    ) -> int | None:
        """Insert message if new. Returns row id or None if duplicate."""
        try:
            with self.transaction() as cur:
                cur.execute(
                    """INSERT INTO messages
                       (channel_id, message_id, channel_name, sender, text, timestamp, raw_json)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (channel_id, message_id, channel_name, sender, text, timestamp, raw_json),
                )
                return cur.lastrowid
        except sqlite3.IntegrityError:
            logger.debug("Duplicate message: channel=%s msg=%s", channel_id, message_id)
            return None

    def get_messages_since(
        self, since: str, channel_ids: list[str] | None = None
    ) -> list[dict[str, Any]]:
        """Return messages since a given ISO timestamp, optionally filtered by channels."""
        if channel_ids:
            placeholders = ",".join("?" for _ in channel_ids)
            rows = self.conn.execute(
                f"SELECT * FROM messages WHERE timestamp >= ? AND channel_id IN ({placeholders}) ORDER BY timestamp",
                [since, *channel_ids],
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM messages WHERE timestamp >= ? ORDER BY timestamp",
                (since,),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_recent_messages(self, channel_id: str, limit: int = 50) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM messages WHERE channel_id = ? ORDER BY timestamp DESC LIMIT ?",
            (channel_id, limit),
        ).fetchall()
        return [dict(r) for r in rows]

    # ── Ticker repository ───────────────────────────────────────────

    def insert_tickers(self, tickers: list[str], message_pk: int | None = None, report_pk: int | None = None) -> None:
        if not tickers:
            return
        with self.transaction() as cur:
            cur.executemany(
                "INSERT INTO tickers (message_pk, report_pk, ticker) VALUES (?, ?, ?)",
                [(message_pk, report_pk, t) for t in tickers],
            )

    def get_top_tickers(self, since: str, limit: int = 20) -> list[tuple[str, int]]:
        rows = self.conn.execute(
            """SELECT ticker, COUNT(*) as cnt FROM tickers
               WHERE created_at >= ? GROUP BY ticker ORDER BY cnt DESC LIMIT ?""",
            (since, limit),
        ).fetchall()
        return [(r["ticker"], r["cnt"]) for r in rows]

    # ── Report repository ───────────────────────────────────────────

    def insert_report(
        self,
        report_type: str,
        content: str,
        idempotency_key: str,
        discord_msg_id: str | None = None,
        channel_ids: list[str] | None = None,
    ) -> int | None:
        """Insert report if idempotency key is new. Returns row id or None."""
        try:
            with self.transaction() as cur:
                cur.execute(
                    """INSERT INTO reports
                       (report_type, content, discord_msg_id, channel_ids, idempotency_key)
                       VALUES (?, ?, ?, ?, ?)""",
                    (report_type, content, discord_msg_id, json.dumps(channel_ids or []), idempotency_key),
                )
                return cur.lastrowid
        except sqlite3.IntegrityError:
            logger.debug("Duplicate report: key=%s", idempotency_key)
            return None

    def get_recent_reports(self, report_type: str | None = None, limit: int = 10) -> list[dict[str, Any]]:
        if report_type:
            rows = self.conn.execute(
                "SELECT * FROM reports WHERE report_type = ? ORDER BY created_at DESC LIMIT ?",
                (report_type, limit),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM reports ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    # ── Job run repository ──────────────────────────────────────────

    def start_job_run(self, job_name: str, run_key: str) -> int | None:
        """Start a job run. Returns id if new, None if already exists."""
        try:
            with self.transaction() as cur:
                cur.execute(
                    "INSERT INTO job_runs (job_name, run_key) VALUES (?, ?)",
                    (job_name, run_key),
                )
                return cur.lastrowid
        except sqlite3.IntegrityError:
            logger.debug("Duplicate job run: %s / %s", job_name, run_key)
            return None

    def complete_job_run(self, job_run_id: int, status: str = "completed", error: str | None = None) -> None:
        with self.transaction() as cur:
            cur.execute(
                "UPDATE job_runs SET status = ?, completed_at = ?, error = ? WHERE id = ?",
                (status, _utcnow(), error, job_run_id),
            )
