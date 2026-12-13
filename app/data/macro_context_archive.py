"""Durable, append-only persistence for typed macro driver and calendar context.

This store is intentionally separate from the gold quote archive: macro drivers
and calendar events do not share bid/ask or quote-unit semantics. Raw source
bytes are retained alongside normalized metadata for deterministic replay.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

from app.intelligence.macro_driver_context import MacroDriverObservation, MacroDriverContext
from app.intelligence.macro_event_context import MacroCalendarEvent, MacroEventCalendar


def _iso(value: datetime, name: str) -> str:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware")
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _dt(value: str) -> datetime:
    return datetime.fromisoformat(value).astimezone(timezone.utc)


class MacroContextArchive:
    """SQLite archive with causal reads, payload hashes and retention enforcement."""

    def __init__(self, path: str | Path, *, max_payload_bytes: int = 4 * 1024 * 1024) -> None:
        if isinstance(max_payload_bytes, bool) or not isinstance(max_payload_bytes, int) or max_payload_bytes < 1:
            raise ValueError("max_payload_bytes must be a positive integer")
        self.path = str(path)
        self.max_payload_bytes = max_payload_bytes
        with self._connect() as db:
            mode = db.execute("PRAGMA journal_mode=WAL").fetchone()[0]
            if str(mode).lower() != "wal":
                raise RuntimeError("SQLite WAL mode is required")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS macro_context_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_type TEXT NOT NULL CHECK(event_type IN ('driver','calendar')),
                    provider TEXT NOT NULL,
                    feed_id TEXT NOT NULL,
                    instrument TEXT NOT NULL,
                    source_key TEXT NOT NULL,
                    source_timestamp TEXT NOT NULL,
                    received_at TEXT NOT NULL,
                    normalized_json TEXT NOT NULL,
                    raw_payload BLOB NOT NULL,
                    payload_sha256 TEXT NOT NULL,
                    rights_status TEXT NOT NULL CHECK(rights_status IN ('research_approved','commercial_approved')),
                    rights_evidence_ref TEXT NOT NULL,
                    retention_expires_at TEXT,
                    UNIQUE(event_type, provider, feed_id, instrument, source_key)
                );
                CREATE INDEX IF NOT EXISTS idx_macro_context_driver_time
                  ON macro_context_events(event_type, provider, feed_id, source_timestamp, event_id);
                CREATE INDEX IF NOT EXISTS idx_macro_context_calendar_time
                  ON macro_context_events(event_type, provider, received_at, event_id);
                CREATE TRIGGER IF NOT EXISTS macro_context_no_update
                  BEFORE UPDATE ON macro_context_events
                  BEGIN SELECT RAISE(ABORT, 'macro_context_events is append-only'); END;
                CREATE TABLE IF NOT EXISTS macro_context_purge_guard (
                    id INTEGER PRIMARY KEY CHECK(id=1), active INTEGER NOT NULL CHECK(active IN (0,1))
                );
                INSERT OR IGNORE INTO macro_context_purge_guard(id,active) VALUES(1,0);
                CREATE TABLE IF NOT EXISTS macro_context_purge_log (
                    purge_id INTEGER PRIMARY KEY AUTOINCREMENT, event_id INTEGER NOT NULL,
                    purged_at TEXT NOT NULL, payload_sha256 TEXT NOT NULL,
                    retention_expires_at TEXT NOT NULL
                );
                CREATE TRIGGER IF NOT EXISTS macro_context_purge_log_no_update
                  BEFORE UPDATE ON macro_context_purge_log
                  BEGIN SELECT RAISE(ABORT, 'macro_context_purge_log is append-only'); END;
                CREATE TRIGGER IF NOT EXISTS macro_context_purge_log_no_delete
                  BEFORE DELETE ON macro_context_purge_log
                  BEGIN SELECT RAISE(ABORT, 'macro_context_purge_log is append-only'); END;
                CREATE TRIGGER IF NOT EXISTS macro_context_no_delete
                  BEFORE DELETE ON macro_context_events
                  WHEN (SELECT active FROM macro_context_purge_guard WHERE id=1) != 1
                  BEGIN SELECT RAISE(ABORT, 'macro_context_events is append-only except audited retention purge'); END;
            """)

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=30.0)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=30000")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        return db

    def _append(self, *, event_type: str, provider: str, feed_id: str, instrument: str,
                source_key: str, source_timestamp: datetime, received_at: datetime,
                normalized: dict, raw_payload: bytes, rights_status: str,
                rights_evidence_ref: str, retention_expires_at: datetime | None) -> int:
        if not isinstance(raw_payload, bytes) or not raw_payload:
            raise ValueError("raw_payload must contain the original non-empty source bytes")
        if len(raw_payload) > self.max_payload_bytes:
            raise ValueError("raw_payload exceeds max_payload_bytes")
        if rights_status not in ("research_approved", "commercial_approved"):
            raise PermissionError("macro archive requires approved data rights")
        if not rights_evidence_ref.strip():
            raise ValueError("rights_evidence_ref is required")
        source_iso, received_iso = _iso(source_timestamp, "source_timestamp"), _iso(received_at, "received_at")
        expiry_iso = _iso(retention_expires_at, "retention_expires_at") if retention_expires_at else None
        body = json.dumps(normalized, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        digest = hashlib.sha256(raw_payload).hexdigest()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""
                SELECT event_id, normalized_json, payload_sha256, source_timestamp, received_at,
                       rights_status, rights_evidence_ref
                FROM macro_context_events
                WHERE event_type=? AND provider=? AND feed_id=? AND instrument=? AND source_key=?
            """, (event_type, provider, feed_id, instrument, source_key)).fetchone()
            if row:
                same = (row["normalized_json"] == body and row["payload_sha256"] == digest
                        and row["source_timestamp"] == source_iso and row["received_at"] == received_iso
                        and row["rights_status"] == rights_status
                        and row["rights_evidence_ref"] == rights_evidence_ref)
                if not same:
                    raise ValueError("source identity already exists with conflicting event data")
                return int(row["event_id"])
            cur = db.execute("""
                INSERT INTO macro_context_events
                (event_type,provider,feed_id,instrument,source_key,source_timestamp,received_at,
                 normalized_json,raw_payload,payload_sha256,rights_status,rights_evidence_ref,retention_expires_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (event_type,provider,feed_id,instrument,source_key,source_iso,received_iso,
                  body,sqlite3.Binary(raw_payload),digest,rights_status,rights_evidence_ref,expiry_iso))
            return int(cur.lastrowid)

    def append_driver(self, observation: MacroDriverObservation, *, raw_payload: bytes,
                      retention_expires_at: datetime | None = None) -> int:
        if not isinstance(observation, MacroDriverObservation):
            raise TypeError("observation must be MacroDriverObservation")
        normalized = {
            "provider": observation.provider, "feed_id": observation.feed_id,
            "instrument": observation.instrument, "driver_kind": observation.driver_kind,
            "source_timestamp": _iso(observation.source_timestamp, "source_timestamp"),
            "received_at": _iso(observation.received_at, "received_at"),
            "value": str(observation.value), "unit": observation.unit,
            "rights_status": observation.rights_status,
            "rights_evidence_ref": observation.rights_evidence_ref,
        }
        key = f"{observation.driver_kind}:{normalized['source_timestamp']}"
        return self._append(
            event_type="driver", provider=observation.provider, feed_id=observation.feed_id,
            instrument=observation.instrument, source_key=key,
            source_timestamp=observation.source_timestamp, received_at=observation.received_at,
            normalized=normalized, raw_payload=raw_payload, rights_status=observation.rights_status,
            rights_evidence_ref=observation.rights_evidence_ref,
            retention_expires_at=retention_expires_at,
        )

    def append_calendar(self, event: MacroCalendarEvent, *, raw_payload: bytes,
                        retention_expires_at: datetime | None = None) -> int:
        if not isinstance(event, MacroCalendarEvent):
            raise TypeError("event must be MacroCalendarEvent")
        normalized = {
            "provider": event.provider, "event_id": event.event_id, "region": event.region,
            "category": event.category, "title": event.title,
            "scheduled_at": _iso(event.scheduled_at, "scheduled_at"),
            "published_at": _iso(event.published_at, "published_at") if event.published_at else None,
            "received_at": _iso(event.received_at, "received_at"),
            "importance": event.importance, "rights_status": event.rights_status,
            "rights_evidence_ref": event.rights_evidence_ref,
        }
        return self._append(
            event_type="calendar", provider=event.provider, feed_id="calendar",
            instrument="calendar_event", source_key=event.event_id,
            source_timestamp=event.scheduled_at, received_at=event.received_at,
            normalized=normalized, raw_payload=raw_payload, rights_status=event.rights_status,
            rights_evidence_ref=event.rights_evidence_ref,
            retention_expires_at=retention_expires_at,
        )

    def load_driver_context(self, *, event_time: datetime, availability_time: datetime,
                            lookback,
                            min_observations: int = 2, max_streams: int = 24,
                            max_observations_per_stream: int = 10_000) -> MacroDriverContext:
        event_iso = _iso(event_time, "event_time")
        available_iso = _iso(availability_time, "availability_time")
        event_time = event_time.astimezone(timezone.utc)
        availability_time = availability_time.astimezone(timezone.utc)
        if availability_time < event_time:
            raise ValueError("availability_time cannot precede event_time")
        if not isinstance(lookback, timedelta) or lookback <= timedelta(0):
            raise ValueError("lookback must be a positive timedelta")
        start_iso = _iso(event_time - lookback, "lookback_start")
        context = MacroDriverContext(max_streams=max_streams,
                                     max_observations_per_stream=max_observations_per_stream)
        with self._connect() as db:
            count = db.execute("""
                SELECT COUNT(*) FROM macro_context_events
                WHERE event_type='driver' AND source_timestamp>=? AND source_timestamp<=?
                  AND received_at<=?
            """, (start_iso,event_iso,available_iso)).fetchone()[0]
            capacity = max_streams * max_observations_per_stream
            if count > capacity:
                raise ValueError("macro driver replay window exceeds configured capacity")
            rows = db.execute("""
                SELECT normalized_json FROM macro_context_events
                WHERE event_type='driver' AND source_timestamp>=? AND source_timestamp<=?
                  AND received_at<=? ORDER BY provider,feed_id,instrument,source_timestamp,event_id
            """, (start_iso,event_iso,available_iso)).fetchall()
        for row in rows:
            item = json.loads(row["normalized_json"])
            context.ingest(MacroDriverObservation(
                provider=item["provider"], feed_id=item["feed_id"], instrument=item["instrument"],
                driver_kind=item["driver_kind"], source_timestamp=_dt(item["source_timestamp"]),
                received_at=_dt(item["received_at"]), value=item["value"], unit=item["unit"],
                rights_status=item["rights_status"], rights_evidence_ref=item["rights_evidence_ref"],
            ))
        return context

    def load_calendar_events(self, *, availability_time: datetime,
                             max_events: int = 500) -> tuple[MacroCalendarEvent, ...]:
        available_iso = _iso(availability_time, "availability_time")
        with self._connect() as db:
            rows = db.execute("""
                SELECT normalized_json FROM macro_context_events
                WHERE event_type='calendar' AND received_at<=?
                ORDER BY source_timestamp,provider,source_key LIMIT ?
            """, (available_iso, max_events + 1)).fetchall()
        if len(rows) > max_events:
            raise ValueError("macro event archive exceeds configured capacity")
        events = []
        for row in rows:
            item = json.loads(row["normalized_json"])
            events.append(MacroCalendarEvent(
                provider=item["provider"], event_id=item["event_id"], region=item["region"],
                category=item["category"], title=item["title"],
                scheduled_at=_dt(item["scheduled_at"]),
                published_at=_dt(item["published_at"]) if item["published_at"] else None,
                received_at=_dt(item["received_at"]), importance=item["importance"],
                rights_status=item["rights_status"], rights_evidence_ref=item["rights_evidence_ref"],
            ))
        return tuple(events)

    def purge_expired(self, *, as_of: datetime) -> tuple[int, ...]:
        now = _iso(as_of, "as_of")
        removed = []
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute("""
                SELECT event_id,payload_sha256,retention_expires_at FROM macro_context_events
                WHERE retention_expires_at IS NOT NULL AND retention_expires_at<=?
                ORDER BY event_id
            """, (now,)).fetchall()
            db.execute("UPDATE macro_context_purge_guard SET active=1 WHERE id=1")
            try:
                for row in rows:
                    db.execute("DELETE FROM macro_context_events WHERE event_id=?", (row["event_id"],))
                    db.execute("""
                        INSERT INTO macro_context_purge_log(event_id,purged_at,payload_sha256,retention_expires_at)
                        VALUES(?,?,?,?)
                    """, (row["event_id"],now,row["payload_sha256"],row["retention_expires_at"]))
                    removed.append(int(row["event_id"]))
            finally:
                db.execute("UPDATE macro_context_purge_guard SET active=0 WHERE id=1")
        return tuple(removed)

    def verify_event(self, event_id: int) -> bool:
        with self._connect() as db:
            row = db.execute("SELECT raw_payload,payload_sha256 FROM macro_context_events WHERE event_id=?",
                             (event_id,)).fetchone()
        if row is None:
            raise KeyError(f"macro context event not found: {event_id}")
        return hashlib.sha256(bytes(row["raw_payload"])).hexdigest() == row["payload_sha256"]

    def integrity_check(self) -> tuple[str, ...]:
        with self._connect() as db:
            return tuple(str(row[0]) for row in db.execute("PRAGMA integrity_check").fetchall())
