"""Durable, monotonic consumer checkpoints for cross-market archive replay."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path


class CrossMarketReplayCursorStore:
    """Persist per-consumer, per-provider/feed append-order checkpoints.

    Advance only after the consumer has durably committed the replay result.
    Compare-and-set protects against concurrent workers; cursors cannot regress
    or point at an event belonging to another provider/feed.
    """

    def __init__(self, database_path: str | Path) -> None:
        self.database_path = str(database_path)
        with self._connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS cross_market_replay_cursors (
                    consumer_id TEXT NOT NULL CHECK (length(trim(consumer_id)) > 0),
                    provider TEXT NOT NULL CHECK (length(trim(provider)) > 0),
                    feed_id TEXT NOT NULL CHECK (length(trim(feed_id)) > 0),
                    event_id INTEGER NOT NULL CHECK (event_id >= 0),
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (consumer_id, provider, feed_id)
                )
            """)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.database_path, timeout=30.0)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout = 30000")
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA synchronous = FULL")
        return db

    @staticmethod
    def _validate_identity(consumer_id: str, provider: str, feed_id: str) -> None:
        for value, name in ((consumer_id, "consumer_id"), (provider, "provider"), (feed_id, "feed_id")):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} is required")

    def load(self, consumer_id: str, provider: str, feed_id: str) -> int:
        self._validate_identity(consumer_id, provider, feed_id)
        with self._connect() as db:
            row = db.execute(
                "SELECT event_id FROM cross_market_replay_cursors WHERE consumer_id=? AND provider=? AND feed_id=?",
                (consumer_id, provider, feed_id),
            ).fetchone()
        return int(row["event_id"]) if row is not None else 0

    def advance(
        self, consumer_id: str, provider: str, feed_id: str, event_id: int, *,
        expected_event_id: int,
    ) -> int:
        self._validate_identity(consumer_id, provider, feed_id)
        for value, name in ((event_id, "event_id"), (expected_event_id, "expected_event_id")):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{name} must be a non-negative integer")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT event_id FROM cross_market_replay_cursors WHERE consumer_id=? AND provider=? AND feed_id=?",
                (consumer_id, provider, feed_id),
            ).fetchone()
            current = int(row["event_id"]) if row is not None else 0
            if current != expected_event_id:
                raise RuntimeError("replay cursor compare-and-set conflict")
            if event_id < current:
                raise ValueError("replay cursor cannot move backwards")
            if event_id > 0:
                archived = db.execute(
                    "SELECT 1 FROM cross_market_raw_events WHERE provider=? AND feed_id=? AND event_id=?",
                    (provider, feed_id, event_id),
                ).fetchone()
                if archived is None:
                    raise ValueError("cursor must reference an event in the selected archive feed")
            db.execute("""
                INSERT INTO cross_market_replay_cursors
                    (consumer_id, provider, feed_id, event_id, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(consumer_id, provider, feed_id) DO UPDATE SET
                    event_id=excluded.event_id, updated_at=excluded.updated_at
            """, (
                consumer_id, provider, feed_id, event_id,
                datetime.now(timezone.utc).isoformat(timespec="microseconds"),
            ))
        return event_id
