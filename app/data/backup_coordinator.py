"""Persistent, lease-protected coordinator for verified archive backups.

The coordinator is invoked by an external scheduler (cron, EventBridge, etc.).
It does not start a daemon, configure cloud resources, or send notifications.
Its SQLite state database must be separate from the raw event archive.
"""
from __future__ import annotations

import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Any


def _utc(value: datetime, name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be a timezone-aware datetime")
    return value.astimezone(timezone.utc)


def _stamp(value: datetime) -> str:
    return _utc(value, "timestamp").isoformat(timespec="microseconds")


def _parse(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


@dataclass(frozen=True, slots=True)
class BackupSchedulePolicy:
    interval: timedelta = timedelta(hours=6)
    max_age: timedelta = timedelta(hours=12)
    lease_duration: timedelta = timedelta(minutes=30)
    retry_interval: timedelta = timedelta(minutes=5)

    def __post_init__(self) -> None:
        for name in ("interval", "max_age", "lease_duration", "retry_interval"):
            value = getattr(self, name)
            if not isinstance(value, timedelta) or value.total_seconds() <= 0:
                raise ValueError(f"{name} must be a positive timedelta")


@dataclass(frozen=True, slots=True)
class BackupLease:
    token: str
    claimed_at: datetime
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class BackupCoordinatorStatus:
    last_success_at: datetime | None
    last_attempt_at: datetime | None
    last_error: str | None
    archive_sha256: str | None
    event_count: int | None
    lease_expires_at: datetime | None
    due: bool
    stale: bool
    age: timedelta | None


@dataclass(frozen=True, slots=True)
class BackupRunOutcome:
    status: str
    report: Any | None = None
    error: str | None = None


class BackupLeaseLost(RuntimeError):
    """Raised when a worker tries to complete a lease it no longer owns."""


class BackupCoordinator:
    """SQLite-backed schedule state and non-overlapping backup lease."""

    def __init__(self, state_path: str | Path, policy: BackupSchedulePolicy | None = None):
        self.path = str(state_path)
        self.policy = policy or BackupSchedulePolicy()
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            mode = str(db.execute("PRAGMA journal_mode=WAL").fetchone()[0]).lower()
            if mode != "wal":
                raise RuntimeError(f"could not enable scheduler-state WAL mode: {mode}")
            db.execute("""
                CREATE TABLE IF NOT EXISTS backup_state (
                    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                    last_success_at TEXT,
                    last_attempt_at TEXT,
                    last_error TEXT,
                    archive_sha256 TEXT,
                    event_count INTEGER,
                    lease_token TEXT,
                    lease_claimed_at TEXT,
                    lease_expires_at TEXT
                )
            """)
            db.execute("""
                INSERT OR IGNORE INTO backup_state (singleton) VALUES (1)
            """)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=30.0, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=30000")
        db.execute("PRAGMA synchronous=FULL")
        return db

    def _row(self, db: sqlite3.Connection) -> sqlite3.Row:
        row = db.execute("SELECT * FROM backup_state WHERE singleton=1").fetchone()
        if row is None:
            raise RuntimeError("backup coordinator state row is missing")
        return row

    def claim_if_due(self, now: datetime) -> BackupLease | None:
        instant = _utc(now, "now")
        now_text = _stamp(instant)
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = self._row(db)
            expiry = _parse(row["lease_expires_at"])
            if row["lease_token"] and expiry and expiry > instant:
                db.commit()
                return None
            expired_lease = bool(row["lease_token"] and expiry and expiry <= instant)

            last_success = _parse(row["last_success_at"])
            if last_success and instant < last_success + self.policy.interval:
                db.commit()
                return None

            last_attempt = _parse(row["last_attempt_at"])
            if (
                not expired_lease
                and row["last_error"] is not None
                and last_attempt
                and instant < last_attempt + self.policy.retry_interval
            ):
                db.commit()
                return None

            token = secrets.token_urlsafe(32)
            expires = instant + self.policy.lease_duration
            db.execute("""
                UPDATE backup_state
                SET last_attempt_at=?, last_error=NULL, lease_token=?,
                    lease_claimed_at=?, lease_expires_at=?
                WHERE singleton=1
            """, (now_text, token, now_text, _stamp(expires)))
            db.commit()
            return BackupLease(token=token, claimed_at=instant, expires_at=expires)

    def _require_lease(self, db: sqlite3.Connection, token: str, now: datetime) -> sqlite3.Row:
        if not isinstance(token, str) or not token:
            raise ValueError("lease token is required")
        row = self._row(db)
        expiry = _parse(row["lease_expires_at"])
        if row["lease_token"] != token or expiry is None or expiry <= now:
            raise BackupLeaseLost("backup lease is missing, expired, or owned by another run")
        return row

    def complete_success(
        self, token: str, now: datetime, *, archive_sha256: str, event_count: int
    ) -> None:
        instant = _utc(now, "now")
        if not isinstance(archive_sha256, str) or len(archive_sha256) != 64:
            raise ValueError("archive_sha256 must be a 64-character digest")
        try:
            int(archive_sha256, 16)
        except ValueError as exc:
            raise ValueError("archive_sha256 must be hexadecimal") from exc
        if not isinstance(event_count, int) or isinstance(event_count, bool) or event_count < 0:
            raise ValueError("event_count must be a non-negative integer")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self._require_lease(db, token, instant)
            db.execute("""
                UPDATE backup_state
                SET last_success_at=?, last_error=NULL, archive_sha256=?,
                    event_count=?, lease_token=NULL, lease_claimed_at=NULL,
                    lease_expires_at=NULL
                WHERE singleton=1
            """, (_stamp(instant), archive_sha256.lower(), event_count))
            db.commit()

    def complete_failure(self, token: str, now: datetime, error: str) -> None:
        instant = _utc(now, "now")
        if not isinstance(error, str) or not error.strip():
            raise ValueError("error must be a non-empty string")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self._require_lease(db, token, instant)
            db.execute("""
                UPDATE backup_state
                SET last_error=?, lease_token=NULL, lease_claimed_at=NULL,
                    lease_expires_at=NULL
                WHERE singleton=1
            """, (error.strip()[:2_000],))
            db.commit()

    def status(self, now: datetime) -> BackupCoordinatorStatus:
        instant = _utc(now, "now")
        with self._connect() as db:
            row = self._row(db)
        last_success = _parse(row["last_success_at"])
        last_attempt = _parse(row["last_attempt_at"])
        lease_expiry = _parse(row["lease_expires_at"])
        age = instant - last_success if last_success else None
        due = last_success is None or instant >= last_success + self.policy.interval
        stale = last_success is None or age is None or age > self.policy.max_age
        return BackupCoordinatorStatus(
            last_success_at=last_success,
            last_attempt_at=last_attempt,
            last_error=row["last_error"],
            archive_sha256=row["archive_sha256"],
            event_count=row["event_count"],
            lease_expires_at=lease_expiry,
            due=due,
            stale=stale,
            age=age,
        )

    def run_once(
        self,
        publisher: Callable[[], Any],
        now: datetime,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> BackupRunOutcome:
        """Run one due backup; publisher must return a verified archive report.

        The publisher is called only after a durable lease is claimed. It must
        return an object exposing archive_sha256 and event_count, as provided
        by XAMI's verified remote archive publisher.
        """
        lease = self.claim_if_due(now)
        if lease is None:
            return BackupRunOutcome(status="not_due_or_leased")
        completion_clock = clock or (lambda: datetime.now(timezone.utc))
        try:
            report = publisher()
            digest = getattr(report, "archive_sha256", None)
            count = getattr(report, "event_count", None)
            self.complete_success(
                lease.token, _utc(completion_clock(), "completion time"),
                archive_sha256=digest, event_count=count,
            )
            return BackupRunOutcome(status="success", report=report)
        except Exception as exc:
            try:
                self.complete_failure(
                    lease.token, _utc(completion_clock(), "completion time"),
                    f"{type(exc).__name__}: {exc}",
                )
            except BackupLeaseLost:
                # Another invocation may have reclaimed an expired lease. A
                # stale worker must never overwrite the newer run's state.
                pass
            return BackupRunOutcome(status="failed", error=f"{type(exc).__name__}: {exc}")
