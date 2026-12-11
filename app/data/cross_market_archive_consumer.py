"""At-least-once incremental archive consumption with durable per-feed cursors.

Consumers acknowledge only after their derived output is durably committed. If a
process stops before acknowledgement, the same events are replayed after restart.
Cursor updates use compare-and-swap to prevent concurrent consumers from silently
overwriting each other. This module does not infer source-time ordering from IDs.
"""
from __future__ import annotations

import itertools
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.data.cross_market_event_store import CrossMarketEventStore, StoredCrossMarketEvent


def _utc_iso(value: datetime, name: str) -> str:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware")
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


@dataclass(frozen=True, slots=True)
class ConsumerBatch:
    consumer_id: str
    provider: str
    feed_id: str
    previous_event_id: int
    events: tuple[StoredCrossMarketEvent, ...]

    @property
    def next_event_id(self) -> int:
        return self.events[-1].event_id if self.events else self.previous_event_id


class CheckpointConflict(RuntimeError):
    """Raised when another worker has advanced the same consumer/feed cursor."""


class CrossMarketConsumerCheckpointStore:
    """SQLite checkpoint ledger with compare-and-swap and immutable commit history."""

    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        with sqlite3.connect(self.path, timeout=30.0) as db:
            db.execute("PRAGMA journal_mode = WAL")
            db.execute("PRAGMA synchronous = FULL")
            db.execute("""
                CREATE TABLE IF NOT EXISTS cross_market_consumer_checkpoints (
                    consumer_id TEXT NOT NULL, provider TEXT NOT NULL, feed_id TEXT NOT NULL,
                    last_event_id INTEGER NOT NULL CHECK (last_event_id >= 0),
                    updated_at TEXT NOT NULL, PRIMARY KEY(consumer_id, provider, feed_id)
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS cross_market_consumer_checkpoint_history (
                    checkpoint_id INTEGER PRIMARY KEY AUTOINCREMENT, consumer_id TEXT NOT NULL,
                    provider TEXT NOT NULL, feed_id TEXT NOT NULL, previous_event_id INTEGER NOT NULL,
                    committed_event_id INTEGER NOT NULL, committed_at TEXT NOT NULL
                )
            """)
            db.execute("""CREATE TRIGGER IF NOT EXISTS consumer_checkpoint_history_no_update
                BEFORE UPDATE ON cross_market_consumer_checkpoint_history
                BEGIN SELECT RAISE(ABORT, "checkpoint history is append-only"); END""")
            db.execute("""CREATE TRIGGER IF NOT EXISTS consumer_checkpoint_history_no_delete
                BEFORE DELETE ON cross_market_consumer_checkpoint_history
                BEGIN SELECT RAISE(ABORT, "checkpoint history is append-only"); END""")

    @staticmethod
    def _validate_identity(consumer_id: str, provider: str, feed_id: str) -> None:
        for value, name in ((consumer_id, "consumer_id"), (provider, "provider"), (feed_id, "feed_id")):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} is required")

    def load(self, consumer_id: str, provider: str, feed_id: str) -> int:
        self._validate_identity(consumer_id, provider, feed_id)
        with sqlite3.connect(self.path, timeout=30.0) as db:
            row = db.execute("""
                SELECT last_event_id FROM cross_market_consumer_checkpoints
                WHERE consumer_id=? AND provider=? AND feed_id=?
            """, (consumer_id, provider, feed_id)).fetchone()
        return int(row[0]) if row else 0

    def commit(
        self, consumer_id: str, provider: str, feed_id: str, *,
        expected_previous_event_id: int, committed_event_id: int, committed_at: datetime,
    ) -> int:
        self._validate_identity(consumer_id, provider, feed_id)
        for value, name in ((expected_previous_event_id, "expected_previous_event_id"),
                            (committed_event_id, "committed_event_id")):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{name} must be a non-negative integer")
        if committed_event_id <= expected_previous_event_id:
            raise ValueError("committed_event_id must advance the checkpoint")
        committed_at_iso = _utc_iso(committed_at, "committed_at")
        with sqlite3.connect(self.path, timeout=30.0, isolation_level=None) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""
                SELECT last_event_id FROM cross_market_consumer_checkpoints
                WHERE consumer_id=? AND provider=? AND feed_id=?
            """, (consumer_id, provider, feed_id)).fetchone()
            current = int(row[0]) if row else 0
            if current != expected_previous_event_id:
                db.rollback()
                raise CheckpointConflict(
                    f"checkpoint changed: expected {expected_previous_event_id}, found {current}"
                )
            if row is None:
                db.execute("""
                    INSERT INTO cross_market_consumer_checkpoints
                    (consumer_id, provider, feed_id, last_event_id, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                """, (consumer_id, provider, feed_id, committed_event_id, committed_at_iso))
            else:
                db.execute("""
                    UPDATE cross_market_consumer_checkpoints SET last_event_id=?, updated_at=?
                    WHERE consumer_id=? AND provider=? AND feed_id=?
                """, (committed_event_id, committed_at_iso, consumer_id, provider, feed_id))
            db.execute("""
                INSERT INTO cross_market_consumer_checkpoint_history
                (consumer_id, provider, feed_id, previous_event_id, committed_event_id, committed_at)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (consumer_id, provider, feed_id, expected_previous_event_id, committed_event_id, committed_at_iso))
            db.commit()
        return committed_event_id

    def history(self, consumer_id: str, provider: str, feed_id: str) -> tuple[tuple[int, int, str], ...]:
        self._validate_identity(consumer_id, provider, feed_id)
        with sqlite3.connect(self.path, timeout=30.0) as db:
            rows = db.execute("""
                SELECT previous_event_id, committed_event_id, committed_at
                FROM cross_market_consumer_checkpoint_history
                WHERE consumer_id=? AND provider=? AND feed_id=? ORDER BY checkpoint_id
            """, (consumer_id, provider, feed_id)).fetchall()
        return tuple((int(row[0]), int(row[1]), str(row[2])) for row in rows)


class CrossMarketArchiveConsumer:
    """Read bounded archive batches and acknowledge only after durable processing."""

    def __init__(self, archive: CrossMarketEventStore, checkpoints: CrossMarketConsumerCheckpointStore):
        self.archive = archive
        self.checkpoints = checkpoints

    def read_batch(self, consumer_id: str, provider: str, feed_id: str, *, limit: int = 1_000) -> ConsumerBatch:
        self.checkpoints._validate_identity(consumer_id, provider, feed_id)
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise ValueError("limit must be a positive integer")
        previous = self.checkpoints.load(consumer_id, provider, feed_id)
        events = tuple(itertools.islice(
            self.archive.iter_events_after_id(provider, feed_id, event_id=previous, batch_size=limit), limit
        ))
        return ConsumerBatch(
            consumer_id=consumer_id, provider=provider, feed_id=feed_id,
            previous_event_id=previous, events=events,
        )

    def acknowledge(self, batch: ConsumerBatch, *, committed_at: datetime) -> int:
        if not isinstance(batch, ConsumerBatch):
            raise TypeError("batch must be a ConsumerBatch")
        if not batch.events:
            raise ValueError("cannot acknowledge an empty batch")
        if any(event.observation.provider != batch.provider or event.observation.feed_id != batch.feed_id
               for event in batch.events):
            raise ValueError("batch contains an event from another provider/feed")
        ids = tuple(event.event_id for event in batch.events)
        if any(left >= right for left, right in zip(ids, ids[1:])) or ids[0] <= batch.previous_event_id:
            raise ValueError("batch event IDs must be strictly ordered after the previous cursor")
        archived = tuple(itertools.islice(
            self.archive.iter_events_after_id(batch.provider, batch.feed_id,
                                               event_id=batch.previous_event_id, batch_size=len(ids)),
            len(ids),
        ))
        if tuple(event.event_id for event in archived) != ids:
            raise ValueError("batch does not match the next contiguous archived feed events")
        if any(not self.archive.verify_event(event_id) for event_id in ids):
            raise ValueError("batch contains an archived payload hash mismatch")
        return self.checkpoints.commit(
            batch.consumer_id, batch.provider, batch.feed_id,
            expected_previous_event_id=batch.previous_event_id,
            committed_event_id=batch.next_event_id, committed_at=committed_at,
        )
