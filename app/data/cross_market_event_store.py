"""Durable, instrument-aware archive for approved cross-market gold observations.

This archive is deliberately separate from the legacy XAUUSD-only raw_provider_events
table. It stores normalized identity/quote metadata alongside exact provider bytes so
authorized streams can be reconstructed after restart without blending instruments.
"""
from __future__ import annotations

import hashlib
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.intelligence.cross_market import GoldMarketObservation


def _utc_iso(value: datetime, name: str) -> str:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware")
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


@dataclass(frozen=True, slots=True)
class StoredCrossMarketEvent:
    event_id: int
    observation: GoldMarketObservation
    content_type: str
    payload: bytes
    sha256: str
    source_event_id: str | None
    retention_expires_at: datetime | None


class CrossMarketEventStore:
    """Append-only SQLite archive; archive order is event_id, not market time.

    Late/out-of-order provider events are retained faithfully for diagnosis. The
    event-time synchronizer must decide whether they are eligible for a causal
    feature window; this store never silently sorts or drops them.
    """

    def __init__(self, path: str | Path, *, max_payload_bytes: int = 16 * 1024 * 1024):
        if isinstance(max_payload_bytes, bool) or not isinstance(max_payload_bytes, int) or max_payload_bytes < 1:
            raise ValueError("max_payload_bytes must be a positive integer")
        self.path = str(path)
        self.max_payload_bytes = max_payload_bytes
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=30.0)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout = 30000")
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA synchronous = FULL")
        return db

    def _initialize(self) -> None:
        with self._connect() as db:
            mode = db.execute("PRAGMA journal_mode = WAL").fetchone()[0]
            if str(mode).lower() != "wal":
                raise RuntimeError(f"could not enable SQLite WAL mode: {mode}")
            db.execute("""
                CREATE TABLE IF NOT EXISTS cross_market_raw_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    provider TEXT NOT NULL CHECK (length(trim(provider)) > 0),
                    feed_id TEXT NOT NULL CHECK (length(trim(feed_id)) > 0),
                    instrument TEXT NOT NULL CHECK (length(trim(instrument)) > 0),
                    market_type TEXT NOT NULL CHECK (market_type IN ('broker_cfd','spot_otc','gold_future','gold_etf')),
                    contract_month TEXT NOT NULL DEFAULT '',
                    source_timestamp TEXT NOT NULL,
                    received_at TEXT NOT NULL,
                    bid TEXT NOT NULL,
                    ask TEXT NOT NULL,
                    currency TEXT NOT NULL CHECK (length(currency) = 3),
                    quote_unit TEXT NOT NULL CHECK (length(trim(quote_unit)) > 0),
                    content_type TEXT NOT NULL CHECK (length(trim(content_type)) > 0),
                    payload BLOB NOT NULL,
                    payload_sha256 TEXT NOT NULL CHECK (length(payload_sha256) = 64),
                    source_event_id TEXT,
                    rights_status TEXT NOT NULL CHECK (rights_status IN ('research_approved','commercial_approved')),
                    rights_evidence_ref TEXT NOT NULL CHECK (length(trim(rights_evidence_ref)) > 0),
                    retention_expires_at TEXT,
                    UNIQUE(provider, feed_id, instrument, market_type, contract_month, source_event_id)
                )
            """)
            db.execute("""
                CREATE INDEX IF NOT EXISTS idx_cross_market_feed_event
                ON cross_market_raw_events(provider, feed_id, event_id)
            """)
            db.execute("""
                CREATE INDEX IF NOT EXISTS idx_cross_market_feed_source_time
                ON cross_market_raw_events(provider, feed_id, source_timestamp, event_id)
            """)
            db.execute("""
                CREATE TRIGGER IF NOT EXISTS cross_market_events_no_update
                BEFORE UPDATE ON cross_market_raw_events
                BEGIN SELECT RAISE(ABORT, 'cross_market_raw_events is append-only'); END
            """)
            columns = {row[1] for row in db.execute('PRAGMA table_info(cross_market_raw_events)')}
            if 'retention_expires_at' not in columns:
                db.execute('ALTER TABLE cross_market_raw_events ADD COLUMN retention_expires_at TEXT')
            db.execute("""
                CREATE TABLE IF NOT EXISTS cross_market_retention_purge_guard (
                    id INTEGER PRIMARY KEY CHECK (id = 1), active INTEGER NOT NULL CHECK (active IN (0,1))
                )
            """)
            db.execute('INSERT OR IGNORE INTO cross_market_retention_purge_guard(id, active) VALUES (1, 0)')
            db.execute("""
                CREATE TABLE IF NOT EXISTS cross_market_retention_purge_log (
                    purge_id INTEGER PRIMARY KEY AUTOINCREMENT, event_id INTEGER NOT NULL,
                    purged_at TEXT NOT NULL, provider TEXT NOT NULL, feed_id TEXT NOT NULL,
                    instrument TEXT NOT NULL, market_type TEXT NOT NULL, payload_sha256 TEXT NOT NULL,
                    retention_expires_at TEXT NOT NULL
                )
            """)
            db.execute("""CREATE TRIGGER IF NOT EXISTS cross_market_retention_log_no_update
                BEFORE UPDATE ON cross_market_retention_purge_log
                BEGIN SELECT RAISE(ABORT, 'cross_market_retention_purge_log is append-only'); END""")
            db.execute("""CREATE TRIGGER IF NOT EXISTS cross_market_retention_log_no_delete
                BEFORE DELETE ON cross_market_retention_purge_log
                BEGIN SELECT RAISE(ABORT, 'cross_market_retention_purge_log is append-only'); END""")
            db.execute('DROP TRIGGER IF EXISTS cross_market_events_no_delete')
            db.execute("""
                CREATE TRIGGER IF NOT EXISTS cross_market_events_no_delete
                BEFORE DELETE ON cross_market_raw_events
                WHEN (SELECT active FROM cross_market_retention_purge_guard WHERE id=1) != 1
                BEGIN SELECT RAISE(ABORT, 'cross_market_raw_events is append-only except audited retention purge'); END
            """)

    def append(
        self,
        observation: GoldMarketObservation,
        *,
        payload: bytes,
        content_type: str = "application/octet-stream",
        source_event_id: str | None = None,
        retention_expires_at: datetime | None = None,
    ) -> int:
        """Persist one event using the same atomic batch implementation."""
        return self.append_many(({
            "observation": observation, "payload": payload, "content_type": content_type,
            "source_event_id": source_event_id, "retention_expires_at": retention_expires_at,
        },))[0]

    def append_many(self, events) -> tuple[int, ...]:
        """Validate and append a complete batch in one SQLite transaction.

        Any invalid event, conflicting provider ID, or database error rolls back
        every insert in the batch. Events without provider IDs remain distinct.
        """
        prepared = []
        for item in events:
            if not isinstance(item, dict):
                raise TypeError("each event must be a mapping")
            observation = item.get("observation")
            payload = item.get("payload")
            content_type = item.get("content_type", "application/octet-stream")
            source_event_id = item.get("source_event_id")
            retention_expires_at = item.get("retention_expires_at")
            if not isinstance(observation, GoldMarketObservation):
                raise TypeError("observation must be a GoldMarketObservation")
            if not isinstance(payload, bytes):
                raise TypeError("payload must be original bytes; do not re-serialize parsed data")
            if not payload:
                raise ValueError("payload must not be empty")
            if len(payload) > self.max_payload_bytes:
                raise ValueError("payload exceeds configured max_payload_bytes")
            if not isinstance(content_type, str) or not content_type.strip():
                raise ValueError("content_type is required")
            if source_event_id is not None and (
                not isinstance(source_event_id, str) or not source_event_id.strip()
            ):
                raise ValueError("source_event_id must be non-empty when supplied")
            source_time = _utc_iso(observation.source_timestamp, "source_timestamp")
            received = _utc_iso(observation.received_at, "received_at")
            expiry = _utc_iso(retention_expires_at, "retention_expires_at") if retention_expires_at is not None else None
            prepared.append((
                observation, payload, content_type, source_event_id, expiry,
                source_time, received, observation.contract_month or "",
                str(observation.bid), str(observation.ask), hashlib.sha256(payload).hexdigest(),
            ))

        ids = []
        with self._connect() as db:
            # Serialize identity lookups with inserts across concurrent writers.
            # Otherwise two processes can both observe a missing provider ID before
            # either inserts it, turning a valid retry into a uniqueness failure.
            db.execute('BEGIN IMMEDIATE')
            for (observation, payload, content_type, source_event_id, expiry,
                 source_time, received, contract_month, bid, ask, digest) in prepared:
                if source_event_id is not None:
                    existing = db.execute("""
                        SELECT * FROM cross_market_raw_events
                        WHERE provider=? AND feed_id=? AND instrument=? AND market_type=?
                          AND contract_month=? AND source_event_id=?
                    """, (observation.provider, observation.feed_id, observation.instrument,
                          observation.market_type, contract_month, source_event_id)).fetchone()
                    if existing is not None:
                        same = (
                            existing["payload_sha256"] == digest
                            and existing["source_timestamp"] == source_time
                            and existing["received_at"] == received
                            and existing["bid"] == bid and existing["ask"] == ask
                            and existing["currency"] == observation.currency
                            and existing["quote_unit"] == observation.quote_unit
                            and existing["rights_status"] == observation.rights_status
                            and existing["rights_evidence_ref"] == observation.rights_evidence_ref
                            and existing["content_type"] == content_type
                            # Retention is not event identity; retries preserve the original stored deadline.
                        )
                        if not same:
                            raise ValueError("source_event_id already exists with conflicting event data")
                        ids.append(int(existing["event_id"]))
                        continue
                cursor = db.execute("""
                    INSERT INTO cross_market_raw_events (
                        provider, feed_id, instrument, market_type, contract_month,
                        source_timestamp, received_at, bid, ask, currency, quote_unit,
                        content_type, payload, payload_sha256, source_event_id,
                        rights_status, rights_evidence_ref, retention_expires_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (observation.provider, observation.feed_id, observation.instrument,
                      observation.market_type, contract_month, source_time, received,
                      bid, ask, observation.currency, observation.quote_unit, content_type,
                      sqlite3.Binary(payload), digest, source_event_id,
                      observation.rights_status, observation.rights_evidence_ref, expiry))
                ids.append(int(cursor.lastrowid))
        return tuple(ids)

    @staticmethod
    def _decode(row: sqlite3.Row) -> StoredCrossMarketEvent:
        observation = GoldMarketObservation(
            provider=row["provider"], feed_id=row["feed_id"], instrument=row["instrument"],
            market_type=row["market_type"], contract_month=row["contract_month"] or None,
            source_timestamp=datetime.fromisoformat(row["source_timestamp"]),
            received_at=datetime.fromisoformat(row["received_at"]),
            bid=row["bid"], ask=row["ask"], currency=row["currency"],
            quote_unit=row["quote_unit"], rights_status=row["rights_status"],
            rights_evidence_ref=row["rights_evidence_ref"],
        )
        payload = bytes(row["payload"])
        return StoredCrossMarketEvent(
            event_id=int(row["event_id"]), observation=observation,
            content_type=row["content_type"], payload=payload,
            sha256=row["payload_sha256"], source_event_id=row["source_event_id"],
            retention_expires_at=datetime.fromisoformat(row["retention_expires_at"]) if row["retention_expires_at"] else None,
        )

    def iter_events_after_id(
        self, provider: str, feed_id: str, *, event_id: int = 0, batch_size: int = 1_000
    ):
        """Resume one provider/feed in immutable append order using a durable cursor."""
        if not isinstance(event_id, int) or isinstance(event_id, bool) or event_id < 0:
            raise ValueError("event_id must be a non-negative integer")
        if not isinstance(batch_size, int) or isinstance(batch_size, bool) or batch_size < 1:
            raise ValueError("batch_size must be a positive integer")
        db = self._connect()
        try:
            cursor = db.execute("""
                SELECT * FROM cross_market_raw_events
                WHERE provider=? AND feed_id=? AND event_id>?
                ORDER BY event_id ASC
            """, (provider, feed_id, event_id))
            while rows := cursor.fetchmany(batch_size):
                for row in rows:
                    yield self._decode(row)
        finally:
            db.close()

    def stream_high_watermark(self, provider: str, feed_id: str) -> int:
        """Return the latest append ID for a feed without scanning its history."""
        with self._connect() as db:
            row = db.execute(
                "SELECT COALESCE(MAX(event_id), 0) FROM cross_market_raw_events WHERE provider=? AND feed_id=?",
                (provider, feed_id),
            ).fetchone()
        return int(row[0])

    def iter_events_in_source_window(
        self, provider: str, feed_id: str, *, start: datetime, end: datetime,
        max_event_id: int | None = None, batch_size: int = 1_000,
    ):
        """Read a bounded source-time window in append order.

        Timestamps are stored in canonical UTC ISO format, so the indexed
        lexical range matches chronological order. Late arrivals remain
        included because received_at is deliberately not part of this filter.
        """
        start_iso = _utc_iso(start, "start")
        end_iso = _utc_iso(end, "end")
        if start_iso > end_iso:
            raise ValueError("start must not be after end")
        if max_event_id is not None and (
            isinstance(max_event_id, bool) or not isinstance(max_event_id, int) or max_event_id < 0
        ):
            raise ValueError("max_event_id must be a non-negative integer when supplied")
        if not isinstance(batch_size, int) or isinstance(batch_size, bool) or batch_size < 1:
            raise ValueError("batch_size must be a positive integer")
        db = self._connect()
        try:
            if max_event_id is None:
                cursor = db.execute("""
                    SELECT * FROM cross_market_raw_events
                    WHERE provider=? AND feed_id=? AND source_timestamp>=? AND source_timestamp<=?
                    ORDER BY event_id ASC
                """, (provider, feed_id, start_iso, end_iso))
            else:
                cursor = db.execute("""
                    SELECT * FROM cross_market_raw_events
                    WHERE provider=? AND feed_id=? AND source_timestamp>=? AND source_timestamp<=?
                      AND event_id<=?
                    ORDER BY event_id ASC
                """, (provider, feed_id, start_iso, end_iso, max_event_id))
            while rows := cursor.fetchmany(batch_size):
                for row in rows:
                    yield self._decode(row)
        finally:
            db.close()

    def verify_event(self, event_id: int) -> bool:
        """Verify exact archived payload bytes against their SHA-256 digest."""
        with self._connect() as db:
            row = db.execute(
                "SELECT payload,payload_sha256 FROM cross_market_raw_events WHERE event_id=?",
                (event_id,),
            ).fetchone()
        if row is None:
            raise KeyError(f"cross-market raw event not found: {event_id}")
        return hashlib.sha256(bytes(row["payload"])).hexdigest() == row["payload_sha256"]

    def integrity_check(self) -> tuple[str, ...]:
        with self._connect() as db:
            rows = db.execute("PRAGMA integrity_check").fetchall()
        return tuple(str(row[0]) for row in rows)


    def purge_expired(self, *, as_of: datetime) -> tuple[int, ...]:
        """Delete only expired payloads, recording an immutable audit entry per event."""
        cutoff = _utc_iso(as_of, 'as_of')
        purged_at = cutoff
        with self._connect() as db:
            db.execute('BEGIN IMMEDIATE')
            rows = db.execute("""
                SELECT event_id, provider, feed_id, instrument, market_type,
                       payload_sha256, retention_expires_at
                FROM cross_market_raw_events
                WHERE retention_expires_at IS NOT NULL AND retention_expires_at <= ?
                ORDER BY event_id
            """, (cutoff,)).fetchall()
            if not rows:
                db.commit()
                return ()
            db.execute('UPDATE cross_market_retention_purge_guard SET active=1 WHERE id=1')
            for row in rows:
                db.execute("""
                    INSERT INTO cross_market_retention_purge_log(
                        event_id, purged_at, provider, feed_id, instrument, market_type,
                        payload_sha256, retention_expires_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (row['event_id'], purged_at, row['provider'], row['feed_id'],
                      row['instrument'], row['market_type'], row['payload_sha256'],
                      row['retention_expires_at']))
            ids = tuple(int(row['event_id']) for row in rows)
            db.executemany('DELETE FROM cross_market_raw_events WHERE event_id=?', ((event_id,) for event_id in ids))
            db.execute('UPDATE cross_market_retention_purge_guard SET active=0 WHERE id=1')
            db.commit()
            return ids

    def retention_purge_audit(self) -> tuple[dict[str, object], ...]:
        """Return metadata-only purge evidence; original payloads are not retained here."""
        with self._connect() as db:
            rows = db.execute('SELECT * FROM cross_market_retention_purge_log ORDER BY purge_id').fetchall()
        return tuple(dict(row) for row in rows)
