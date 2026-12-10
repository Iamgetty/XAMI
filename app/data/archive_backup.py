"""Consistent, verifiable SQLite archive backups and safe restoration.

These helpers use SQLite's online backup API. They are local recovery tools,
not replication or a substitute for independently stored disaster-recovery copies.
"""
from __future__ import annotations

import hashlib
import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path


_REQUIRED_COLUMNS = {
    "event_id", "provider", "feed_id", "instrument", "market_type",
    "source_timestamp", "received_at", "content_type", "payload",
    "payload_sha256", "source_event_id", "rights_status", "rights_evidence_ref",
}
_REQUIRED_TRIGGERS = {"raw_events_no_update", "raw_events_no_delete"}


@dataclass(frozen=True, slots=True)
class ArchiveVerification:
    path: str
    event_count: int
    verified_event_count: int
    archive_sha256: str
    integrity_check: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ArchiveTransferReport:
    source_path: str
    destination_path: str
    event_count: int
    archive_sha256: str
    operation: str


def _connect(path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(str(path), timeout=30.0)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA busy_timeout = 30000")
    db.execute("PRAGMA foreign_keys = ON")
    return db


def _reserve_destination(path: Path) -> None:
    """Create a new destination atomically; never overwrite an existing path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(descriptor)


def _remove_database_files(path: Path) -> None:
    for candidate in (path, Path(f"{path}-wal"), Path(f"{path}-shm")):
        try:
            candidate.unlink()
        except FileNotFoundError:
            pass


def verify_archive(path: str | Path) -> ArchiveVerification:
    """Verify SQLite integrity, required archive schema, guards and every payload."""
    archive = Path(path)
    if not archive.is_file():
        raise FileNotFoundError(f"archive database does not exist: {archive}")

    db = _connect(archive)
    try:
        integrity = tuple(str(row[0]) for row in db.execute("PRAGMA integrity_check"))
        if integrity != ("ok",):
            raise ValueError(f"SQLite integrity check failed: {integrity}")

        table = db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='raw_provider_events'"
        ).fetchone()
        if table is None:
            raise ValueError("archive is missing raw_provider_events table")
        columns = {
            str(row["name"])
            for row in db.execute("PRAGMA table_info(raw_provider_events)").fetchall()
        }
        if not _REQUIRED_COLUMNS.issubset(columns):
            missing = sorted(_REQUIRED_COLUMNS - columns)
            raise ValueError(f"archive schema is incomplete; missing columns: {missing}")

        triggers = {
            str(row["name"])
            for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type='trigger' "
                "AND tbl_name='raw_provider_events'"
            ).fetchall()
        }
        if not _REQUIRED_TRIGGERS.issubset(triggers):
            raise ValueError("archive is missing append-only protection triggers")

        count = 0
        digest = hashlib.sha256()
        cursor = db.execute(
            "SELECT event_id, payload, payload_sha256 FROM raw_provider_events ORDER BY event_id"
        )
        while rows := cursor.fetchmany(1_000):
            for row in rows:
                payload = bytes(row["payload"])
                actual = hashlib.sha256(payload).hexdigest()
                if actual != row["payload_sha256"]:
                    raise ValueError(f"payload checksum mismatch for event_id={row['event_id']}")
                # Length-prefix fields so the archive digest has an unambiguous encoding.
                identity = f"{int(row['event_id'])}:{actual}".encode("ascii")
                digest.update(len(identity).to_bytes(4, "big"))
                digest.update(identity)
                count += 1

        foreign_key_errors = db.execute("PRAGMA foreign_key_check").fetchall()
        if foreign_key_errors:
            raise ValueError("archive foreign-key check failed")
        return ArchiveVerification(
            path=str(archive.resolve()),
            event_count=count,
            verified_event_count=count,
            archive_sha256=digest.hexdigest(),
            integrity_check=integrity,
        )
    finally:
        db.close()


def backup_archive(store, destination: str | Path) -> ArchiveTransferReport:
    """Create a consistent standalone backup without interrupting archive writers.

    The destination must not exist. SQLite's online backup API captures a
    transactionally consistent database snapshot, including committed WAL data.
    """
    source = Path(store.path)
    target = Path(destination)
    if source.resolve() == target.resolve():
        raise ValueError("backup destination must differ from source archive")
    if not source.is_file():
        raise FileNotFoundError(f"source archive does not exist: {source}")

    _reserve_destination(target)
    try:
        source_db = _connect(source)
        target_db = sqlite3.connect(str(target), timeout=30.0)
        try:
            source_db.backup(target_db, pages=256, sleep=0.01)
            # A backup should be a portable, standalone single-file database.
            mode = str(target_db.execute("PRAGMA journal_mode = DELETE").fetchone()[0]).lower()
            if mode != "delete":
                raise RuntimeError(f"could not make backup standalone: journal_mode={mode}")
            target_db.commit()
        finally:
            target_db.close()
            source_db.close()
        verified = verify_archive(target)
        return ArchiveTransferReport(
            source_path=str(source.resolve()),
            destination_path=verified.path,
            event_count=verified.event_count,
            archive_sha256=verified.archive_sha256,
            operation="backup",
        )
    except Exception:
        _remove_database_files(target)
        raise


def restore_archive(backup: str | Path, destination: str | Path) -> ArchiveTransferReport:
    """Restore a verified backup to a new path; the source and existing files stay untouched."""
    source = Path(backup)
    target = Path(destination)
    if source.resolve() == target.resolve():
        raise ValueError("restore destination must differ from backup")
    source_report = verify_archive(source)
    _reserve_destination(target)
    try:
        source_db = sqlite3.connect(str(source), timeout=30.0)
        target_db = sqlite3.connect(str(target), timeout=30.0)
        try:
            source_db.backup(target_db, pages=256, sleep=0.01)
            mode = str(target_db.execute("PRAGMA journal_mode = WAL").fetchone()[0]).lower()
            if mode != "wal":
                raise RuntimeError(f"could not enable WAL on restored archive: journal_mode={mode}")
            target_db.execute("PRAGMA synchronous = FULL")
            target_db.commit()
        finally:
            target_db.close()
            source_db.close()
        restored = verify_archive(target)
        if (
            restored.event_count != source_report.event_count
            or restored.archive_sha256 != source_report.archive_sha256
        ):
            raise ValueError("restored archive does not match verified backup")
        return ArchiveTransferReport(
            source_path=str(source.resolve()),
            destination_path=restored.path,
            event_count=restored.event_count,
            archive_sha256=restored.archive_sha256,
            operation="restore",
        )
    except Exception:
        _remove_database_files(target)
        raise
