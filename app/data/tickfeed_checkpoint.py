"""Restart-persistent checkpoint for the TickFeed incremental collector.

Checkpoint commits are explicit: callers must archive every returned event first,
then acknowledge the poll. A crash before acknowledgement replays the overlap
(at-least-once); it must never silently advance the durable cursor past unarchived
events. TickFeed has no unique tick ID, so exact-once semantics are not claimed.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import json
import sqlite3
from pathlib import Path


class TickFeedCheckpointStore:
    """Atomic SQLite state store scoped to one exact provider/feed/instrument."""

    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        with sqlite3.connect(self.path, timeout=30.0) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=FULL")
            db.execute("""
                CREATE TABLE IF NOT EXISTS tickfeed_collector_checkpoints (
                    provider TEXT NOT NULL,
                    feed_id TEXT NOT NULL,
                    instrument TEXT NOT NULL,
                    cursor TEXT NOT NULL,
                    floor TEXT NOT NULL,
                    seen_json TEXT NOT NULL,
                    requests_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(provider, feed_id, instrument)
                )
            """)

    def load(self, *, provider: str, feed_id: str, instrument: str):
        with sqlite3.connect(self.path, timeout=30.0) as db:
            row = db.execute("""
                SELECT cursor, floor, seen_json, requests_json
                FROM tickfeed_collector_checkpoints
                WHERE provider=? AND feed_id=? AND instrument=?
            """, (provider, feed_id, instrument)).fetchone()
        if row is None:
            return None
        seen = Counter({tuple(item[:3]): int(item[3]) for item in json.loads(row[2])})
        requests = tuple(datetime.fromisoformat(item) for item in json.loads(row[3]))
        return {
            "cursor": datetime.fromisoformat(row[0]),
            "floor": datetime.fromisoformat(row[1]),
            "seen": seen,
            "requests": requests,
        }

    def save(
        self, *, provider: str, feed_id: str, instrument: str,
        cursor: datetime, floor: datetime, seen: Counter,
        requests: tuple[datetime, ...],
    ) -> None:
        if cursor.tzinfo is None or floor.tzinfo is None:
            raise ValueError("checkpoint timestamps must be timezone-aware")
        seen_json = json.dumps([
            [key[0], key[1], key[2], int(count)]
            for key, count in sorted(seen.items()) if count > 0
        ], separators=(",", ":"))
        requests_json = json.dumps([
            item.astimezone(timezone.utc).isoformat() for item in requests
        ], separators=(",", ":"))
        now = datetime.now(timezone.utc).isoformat()
        with sqlite3.connect(self.path, timeout=30.0) as db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            db.execute("""
                INSERT INTO tickfeed_collector_checkpoints(
                    provider, feed_id, instrument, cursor, floor,
                    seen_json, requests_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(provider, feed_id, instrument) DO UPDATE SET
                    cursor=excluded.cursor, floor=excluded.floor,
                    seen_json=excluded.seen_json, requests_json=excluded.requests_json,
                    updated_at=excluded.updated_at
            """, (
                provider, feed_id, instrument, cursor.astimezone(timezone.utc).isoformat(),
                floor.astimezone(timezone.utc).isoformat(), seen_json, requests_json, now,
            ))
            db.commit()
