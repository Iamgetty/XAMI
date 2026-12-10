"""Durable, per-consumer checkpoints for bounded raw XAUUSD replay.

The archive's monotonic event_id, not provider receive time, is the replay
ordering key because feed timestamps can arrive out of order.

Delivery is at-least-once: a crash after downstream processing but before
checkpoint commit may replay the last event. Consumers must tolerate retries.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


def _utc_iso(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("checkpoint timestamp must be timezone-aware")
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


@dataclass(frozen=True, slots=True)
class ReplayCheckpoint:
    consumer_id: str
    provider: str
    feed_id: str
    received_at: datetime
    event_id: int


class ReplayCheckpointStore:
    """Small SQLite checkpoint ledger, isolated by consumer and provider feed."""

    def __init__(self, path: str | Path):
        self.path = str(path)
        with self._connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS replay_checkpoints (
                    consumer_id TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    feed_id TEXT NOT NULL,
                    received_at TEXT NOT NULL,
                    event_id INTEGER NOT NULL CHECK (event_id > 0),
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (consumer_id, provider, feed_id)
                )
            """)

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        return db

    def get(self, consumer_id: str, provider: str, feed_id: str) -> ReplayCheckpoint | None:
        self._validate_identity(consumer_id, provider, feed_id)
        with self._connect() as db:
            row = db.execute("""
                SELECT * FROM replay_checkpoints
                WHERE consumer_id = ? AND provider = ? AND feed_id = ?
            """, (consumer_id, provider, feed_id)).fetchone()
        if row is None:
            return None
        return ReplayCheckpoint(
            consumer_id=row["consumer_id"],
            provider=row["provider"],
            feed_id=row["feed_id"],
            received_at=datetime.fromisoformat(row["received_at"]),
            event_id=int(row["event_id"]),
        )

    def save(
        self,
        consumer_id: str,
        provider: str,
        feed_id: str,
        *,
        received_at: datetime,
        event_id: int,
    ) -> ReplayCheckpoint:
        self._validate_identity(consumer_id, provider, feed_id)
        if not isinstance(event_id, int) or isinstance(event_id, bool) or event_id < 1:
            raise ValueError("event_id must be a positive integer")
        cursor_time = _utc_iso(received_at)
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("""
                SELECT received_at, event_id FROM replay_checkpoints
                WHERE consumer_id = ? AND provider = ? AND feed_id = ?
            """, (consumer_id, provider, feed_id)).fetchone()
            if current is not None:
                old_event_id = int(current["event_id"])
                if event_id < old_event_id:
                    raise ValueError("checkpoint cannot move backwards")
            db.execute("""
                INSERT INTO replay_checkpoints (
                    consumer_id, provider, feed_id, received_at, event_id, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(consumer_id, provider, feed_id) DO UPDATE SET
                    received_at = excluded.received_at,
                    event_id = excluded.event_id,
                    updated_at = excluded.updated_at
            """, (consumer_id, provider, feed_id, cursor_time, event_id, now))
        return ReplayCheckpoint(
            consumer_id=consumer_id,
            provider=provider,
            feed_id=feed_id,
            received_at=datetime.fromisoformat(cursor_time),
            event_id=event_id,
        )

    @staticmethod
    def _validate_identity(consumer_id: str, provider: str, feed_id: str) -> None:
        for value, name in (
            (consumer_id, "consumer_id"),
            (provider, "provider"),
            (feed_id, "feed_id"),
        ):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} is required")
