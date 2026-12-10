"""Write-once local archive for original provider events.

This is an offline research store, not a tamper-proof or production archive.
Only explicitly rights-approved inputs may be appended.
"""
from __future__ import annotations

import hashlib
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Literal


ApprovedRights = Literal["research_approved", "commercial_approved"]
_ALLOWED_MARKET_TYPES = {"spot_otc", "broker_cfd", "other_spot"}


def _utc_iso(value: datetime, name: str) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware")
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


@dataclass(frozen=True, slots=True)
class RawEvent:
    event_id: int
    provider: str
    feed_id: str
    instrument: str
    market_type: str
    source_timestamp: datetime | None
    received_at: datetime
    content_type: str
    payload: bytes
    sha256: str
    source_event_id: str | None
    rights_status: str
    rights_evidence_ref: str


class RawEventStore:
    """Append and verify exact payload bytes while retaining feed provenance.

    Idempotency is applied only when the provider supplies a source_event_id.
    Identical payload bytes without that explicit event identity are retained as
    separate observations; repeated quotes can be legitimate separate events.
    """

    def __init__(self, path: str | Path, *, max_payload_bytes: int = 16 * 1024 * 1024):
        if max_payload_bytes < 1:
            raise ValueError("max_payload_bytes must be positive")
        self.path = str(path)
        self.max_payload_bytes = max_payload_bytes
        self._initialize()

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=30.0)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout = 30000")
        db.execute("PRAGMA foreign_keys = ON")
        # FULL sync asks SQLite to flush the WAL commit before reporting
        # success. Actual guarantees still depend on filesystem/storage.
        db.execute("PRAGMA synchronous = FULL")
        return db

    def _initialize(self) -> None:
        with self._connect() as db:
            mode = db.execute("PRAGMA journal_mode = WAL").fetchone()[0]
            if str(mode).lower() != "wal":
                raise RuntimeError(f"could not enable SQLite WAL mode: {mode}")
            db.execute("""
                CREATE TABLE IF NOT EXISTS raw_provider_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    provider TEXT NOT NULL CHECK (length(trim(provider)) > 0),
                    feed_id TEXT NOT NULL CHECK (length(trim(feed_id)) > 0),
                    instrument TEXT NOT NULL CHECK (instrument = 'XAUUSD'),
                    market_type TEXT NOT NULL CHECK (market_type IN ('spot_otc', 'broker_cfd', 'other_spot')),
                    source_timestamp TEXT,
                    received_at TEXT NOT NULL,
                    content_type TEXT NOT NULL CHECK (length(trim(content_type)) > 0),
                    payload BLOB NOT NULL,
                    payload_sha256 TEXT NOT NULL CHECK (length(payload_sha256) = 64),
                    source_event_id TEXT,
                    rights_status TEXT NOT NULL CHECK (rights_status IN ('research_approved', 'commercial_approved')),
                    rights_evidence_ref TEXT NOT NULL CHECK (length(trim(rights_evidence_ref)) > 0),
                    UNIQUE(provider, feed_id, source_event_id)
                )
            """)
            db.execute("""
                CREATE INDEX IF NOT EXISTS idx_raw_events_feed_received
                ON raw_provider_events(provider, feed_id, received_at, event_id)
            """)
            db.execute("""
                CREATE TRIGGER IF NOT EXISTS raw_events_no_update
                BEFORE UPDATE ON raw_provider_events
                BEGIN
                    SELECT RAISE(ABORT, 'raw_provider_events is append-only');
                END
            """)
            db.execute("""
                CREATE TRIGGER IF NOT EXISTS raw_events_no_delete
                BEFORE DELETE ON raw_provider_events
                BEGIN
                    SELECT RAISE(ABORT, 'raw_provider_events is append-only');
                END
            """)

    def append(
        self,
        *,
        provider: str,
        feed_id: str,
        instrument: str,
        market_type: str,
        received_at: datetime,
        payload: bytes,
        rights_status: ApprovedRights,
        rights_evidence_ref: str,
        content_type: str = "application/octet-stream",
        source_timestamp: datetime | None = None,
        source_event_id: str | None = None,
    ) -> int:
        """Append original bytes; return existing ID for repeated explicit event IDs."""
        for value, name in ((provider, "provider"), (feed_id, "feed_id"),
                            (content_type, "content_type"), (rights_evidence_ref, "rights_evidence_ref")):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} is required")
        if instrument != "XAUUSD":
            raise ValueError("instrument must be exactly XAUUSD")
        if market_type not in _ALLOWED_MARKET_TYPES:
            raise ValueError("market_type must identify a supported spot gold feed")
        if rights_status not in ("research_approved", "commercial_approved"):
            raise PermissionError("raw event storage requires approved dataset rights")
        if not isinstance(payload, bytes):
            raise TypeError("payload must be original bytes; do not re-serialize parsed data")
        if not payload:
            raise ValueError("payload must not be empty")
        if len(payload) > self.max_payload_bytes:
            raise ValueError("payload exceeds configured max_payload_bytes")
        received = _utc_iso(received_at, "received_at")
        source_time = _utc_iso(source_timestamp, "source_timestamp") if source_timestamp else None
        if source_event_id is not None and (not isinstance(source_event_id, str) or not source_event_id.strip()):
            raise ValueError("source_event_id must be non-empty when supplied")

        digest = hashlib.sha256(payload).hexdigest()
        with self._connect() as db:
            if source_event_id is not None:
                existing = db.execute("""
                    SELECT event_id, payload_sha256 FROM raw_provider_events
                    WHERE provider = ? AND feed_id = ? AND source_event_id = ?
                """, (provider, feed_id, source_event_id)).fetchone()
                if existing is not None:
                    if existing["payload_sha256"] != digest:
                        raise ValueError("source_event_id already exists with different payload bytes")
                    return int(existing["event_id"])
            cursor = db.execute("""
                INSERT INTO raw_provider_events (
                    provider, feed_id, instrument, market_type, source_timestamp,
                    received_at, content_type, payload, payload_sha256, source_event_id,
                    rights_status, rights_evidence_ref
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                provider, feed_id, instrument, market_type, source_time, received,
                content_type, sqlite3.Binary(payload), digest, source_event_id,
                rights_status, rights_evidence_ref,
            ))
            return int(cursor.lastrowid)

    def iter_events(
        self, provider: str, feed_id: str, *, batch_size: int = 1_000
    ) -> Iterator[RawEvent]:
        """Stream archived events in bounded batches instead of loading a full feed."""
        if not isinstance(batch_size, int) or isinstance(batch_size, bool) or batch_size < 1:
            raise ValueError("batch_size must be a positive integer")
        db = self._connect()
        try:
            cursor = db.execute("""
                SELECT * FROM raw_provider_events
                WHERE provider = ? AND feed_id = ?
                ORDER BY received_at ASC, event_id ASC
            """, (provider, feed_id))
            while rows := cursor.fetchmany(batch_size):
                for row in rows:
                    yield RawEvent(
                        event_id=row["event_id"], provider=row["provider"], feed_id=row["feed_id"],
                        instrument=row["instrument"], market_type=row["market_type"],
                        source_timestamp=datetime.fromisoformat(row["source_timestamp"]) if row["source_timestamp"] else None,
                        received_at=datetime.fromisoformat(row["received_at"]),
                        content_type=row["content_type"], payload=bytes(row["payload"]),
                        sha256=row["payload_sha256"], source_event_id=row["source_event_id"],
                        rights_status=row["rights_status"], rights_evidence_ref=row["rights_evidence_ref"],
                    )
        finally:
            db.close()


    def iter_events_after(
        self,
        provider: str,
        feed_id: str,
        *,
        received_at: datetime | None = None,
        event_id: int = 0,
        batch_size: int = 1_000,
    ) -> Iterator[RawEvent]:
        """Resume bounded replay after a composite (received_at, event_id) cursor."""
        if not isinstance(batch_size, int) or isinstance(batch_size, bool) or batch_size < 1:
            raise ValueError("batch_size must be a positive integer")
        if not isinstance(event_id, int) or isinstance(event_id, bool) or event_id < 0:
            raise ValueError("event_id must be a non-negative integer")
        if received_at is None:
            if event_id != 0:
                raise ValueError("received_at is required when event_id is non-zero")
            cursor_time = None
        else:
            cursor_time = _utc_iso(received_at, "received_at")

        db = self._connect()
        try:
            if cursor_time is None:
                cursor = db.execute("""
                    SELECT * FROM raw_provider_events
                    WHERE provider = ? AND feed_id = ?
                    ORDER BY received_at ASC, event_id ASC
                """, (provider, feed_id))
            else:
                cursor = db.execute("""
                    SELECT * FROM raw_provider_events
                    WHERE provider = ? AND feed_id = ?
                      AND (received_at > ? OR (received_at = ? AND event_id > ?))
                    ORDER BY received_at ASC, event_id ASC
                """, (provider, feed_id, cursor_time, cursor_time, event_id))
            while rows := cursor.fetchmany(batch_size):
                for row in rows:
                    yield RawEvent(
                        event_id=row["event_id"], provider=row["provider"], feed_id=row["feed_id"],
                        instrument=row["instrument"], market_type=row["market_type"],
                        source_timestamp=datetime.fromisoformat(row["source_timestamp"]) if row["source_timestamp"] else None,
                        received_at=datetime.fromisoformat(row["received_at"]),
                        content_type=row["content_type"], payload=bytes(row["payload"]),
                        sha256=row["payload_sha256"], source_event_id=row["source_event_id"],
                        rights_status=row["rights_status"], rights_evidence_ref=row["rights_evidence_ref"],
                    )
        finally:
            db.close()



    def iter_events_after_id(
        self, provider: str, feed_id: str, *, event_id: int = 0,
        batch_size: int = 1_000
    ) -> Iterator[RawEvent]:
        """Resume in immutable append order after a per-feed archive event ID.

        Provider receive timestamps can move backwards. They are observation
        metadata, not a safe replay cursor; the monotonically assigned archive
        event_id is the durable ordering key.
        """
        if not isinstance(event_id, int) or isinstance(event_id, bool) or event_id < 0:
            raise ValueError("event_id must be a non-negative integer")
        if not isinstance(batch_size, int) or isinstance(batch_size, bool) or batch_size < 1:
            raise ValueError("batch_size must be a positive integer")
        db = self._connect()
        try:
            cursor = db.execute("""
                SELECT * FROM raw_provider_events
                WHERE provider = ? AND feed_id = ? AND event_id > ?
                ORDER BY event_id ASC
            """, (provider, feed_id, event_id))
            while rows := cursor.fetchmany(batch_size):
                for row in rows:
                    yield RawEvent(
                        event_id=row["event_id"], provider=row["provider"], feed_id=row["feed_id"],
                        instrument=row["instrument"], market_type=row["market_type"],
                        source_timestamp=datetime.fromisoformat(row["source_timestamp"]) if row["source_timestamp"] else None,
                        received_at=datetime.fromisoformat(row["received_at"]),
                        content_type=row["content_type"], payload=bytes(row["payload"]),
                        sha256=row["payload_sha256"], source_event_id=row["source_event_id"],
                        rights_status=row["rights_status"], rights_evidence_ref=row["rights_evidence_ref"],
                    )
        finally:
            db.close()

    def iter_events_in_append_order(
        self, provider: str, feed_id: str, *, batch_size: int = 1_000
    ) -> Iterator[RawEvent]:
        """Stream events in durable archive append order (monotonic event_id).

        Receive/source timestamps may be out of order. Recovery must preserve
        the actual append sequence so the aggregator can flag those conditions.
        """
        if not isinstance(batch_size, int) or isinstance(batch_size, bool) or batch_size < 1:
            raise ValueError("batch_size must be a positive integer")
        db = self._connect()
        try:
            cursor = db.execute("""
                SELECT * FROM raw_provider_events
                WHERE provider = ? AND feed_id = ?
                ORDER BY event_id ASC
            """, (provider, feed_id))
            while rows := cursor.fetchmany(batch_size):
                for row in rows:
                    yield RawEvent(
                        event_id=row["event_id"], provider=row["provider"], feed_id=row["feed_id"],
                        instrument=row["instrument"], market_type=row["market_type"],
                        source_timestamp=datetime.fromisoformat(row["source_timestamp"]) if row["source_timestamp"] else None,
                        received_at=datetime.fromisoformat(row["received_at"]),
                        content_type=row["content_type"], payload=bytes(row["payload"]),
                        sha256=row["payload_sha256"], source_event_id=row["source_event_id"],
                        rights_status=row["rights_status"], rights_evidence_ref=row["rights_evidence_ref"],
                    )
        finally:
            db.close()


    def durability_status(self) -> dict[str, str | int]:
        """Report effective SQLite durability settings for this database."""
        with self._connect() as db:
            journal_mode = str(db.execute("PRAGMA journal_mode").fetchone()[0]).lower()
            synchronous = int(db.execute("PRAGMA synchronous").fetchone()[0])
            busy_timeout = int(db.execute("PRAGMA busy_timeout").fetchone()[0])
        return {
            "journal_mode": journal_mode,
            "synchronous": synchronous,
            "busy_timeout_ms": busy_timeout,
        }

    def integrity_check(self) -> tuple[str, ...]:
        """Run SQLite's full integrity_check and return every reported result."""
        with self._connect() as db:
            rows = db.execute("PRAGMA integrity_check").fetchall()
        return tuple(str(row[0]) for row in rows)

    def checkpoint_wal(self, *, mode: str = "PASSIVE") -> tuple[int, int, int]:
        """Request a WAL checkpoint; return SQLite's (busy, log, checkpointed) tuple."""
        allowed = {"PASSIVE", "FULL", "RESTART", "TRUNCATE"}
        if not isinstance(mode, str) or mode.upper() not in allowed:
            raise ValueError("WAL checkpoint mode must be PASSIVE, FULL, RESTART or TRUNCATE")
        with self._connect() as db:
            row = db.execute(f"PRAGMA wal_checkpoint({mode.upper()})").fetchone()
        return int(row[0]), int(row[1]), int(row[2])

    def verify_event(self, event_id: int) -> bool:
        """Verify stored bytes against the recorded SHA-256; missing IDs fail closed."""
        with self._connect() as db:
            row = db.execute(
                "SELECT payload, payload_sha256 FROM raw_provider_events WHERE event_id = ?",
                (event_id,),
            ).fetchone()
        if row is None:
            raise KeyError(f"raw event not found: {event_id}")
        return hashlib.sha256(bytes(row["payload"])).hexdigest() == row["payload_sha256"]
