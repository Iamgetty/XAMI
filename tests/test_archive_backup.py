import json
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.data.archive_backup import backup_archive, restore_archive, verify_archive
from app.data.archive_replay import replay_feed
from app.data.one_second_aggregator import OneSecondAggregator
from app.data.quote_contract import NormalizedQuote
from app.data.raw_event_store import RawEventStore

UTC = timezone.utc


def append(store, index=0):
    stamp = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(milliseconds=index)
    payload = f'{{"symbol":"XAUUSD","bid":"{2000 + index / 100:.2f}","ask":"2000.20"}}'.encode()
    return store.append(
        provider="provider-a",
        feed_id="feed-spot-1",
        instrument="XAUUSD",
        market_type="spot_otc",
        received_at=stamp,
        source_timestamp=stamp,
        content_type="application/json",
        payload=payload,
        rights_status="research_approved",
        rights_evidence_ref="backup-test-rights",
    )


def test_online_backup_contains_committed_wal_events_and_is_standalone(tmp_path):
    source = tmp_path / "active.db"
    store = RawEventStore(source)
    for index in range(5):
        append(store, index)

    backup = tmp_path / "backups" / "snapshot.db"
    report = backup_archive(store, backup)

    assert report.operation == "backup"
    assert report.event_count == 5
    assert report.archive_sha256 == verify_archive(backup).archive_sha256
    assert verify_archive(backup).integrity_check == ("ok",)
    assert not (tmp_path / "backups" / "snapshot.db-wal").exists()
    assert len(list(store.iter_events("provider-a", "feed-spot-1"))) == 5


def test_backup_is_a_consistent_snapshot_while_source_is_writable(tmp_path):
    store = RawEventStore(tmp_path / "concurrent.db")
    for index in range(100):
        append(store, index)

    started = threading.Event()
    failures = []

    def writer():
        try:
            started.set()
            for index in range(100, 160):
                append(store, index)
        except Exception as exc:  # surfaced in the test thread
            failures.append(exc)

    thread = threading.Thread(target=writer)
    thread.start()
    assert started.wait(timeout=2)
    report = backup_archive(store, tmp_path / "concurrent-backup.db")
    thread.join(timeout=5)

    assert not thread.is_alive()
    assert not failures
    assert 100 <= report.event_count <= 160
    verified = verify_archive(report.destination_path)
    assert verified.event_count == report.event_count
    assert verified.archive_sha256 == report.archive_sha256


def test_restore_creates_separate_wal_archive_and_preserves_source(tmp_path):
    store = RawEventStore(tmp_path / "source.db")
    for index in range(4):
        append(store, index)
    backup_path = tmp_path / "backup.db"
    backup_archive(store, backup_path)

    restored_path = tmp_path / "restored.db"
    report = restore_archive(backup_path, restored_path)

    assert report.operation == "restore"
    assert report.event_count == 4
    assert verify_archive(backup_path).archive_sha256 == report.archive_sha256
    assert verify_archive(restored_path).archive_sha256 == report.archive_sha256
    assert RawEventStore(restored_path).durability_status()["journal_mode"] == "wal"
    with sqlite3.connect(restored_path) as db:
        triggers = {row[0] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger'"
        )}
    assert {"raw_events_no_update", "raw_events_no_delete"}.issubset(triggers)
    assert len(list(store.iter_events("provider-a", "feed-spot-1"))) == 4


def test_verification_rejects_payload_checksum_corruption(tmp_path):
    store = RawEventStore(tmp_path / "source.db")
    event_id = append(store)
    path = tmp_path / "corrupt.db"
    backup_archive(store, path)
    with sqlite3.connect(path) as db:
        db.execute("DROP TRIGGER raw_events_no_update")
        db.execute(
            "UPDATE raw_provider_events SET payload=? WHERE event_id=?",
            (b"corrupted", event_id),
        )
        db.execute("""
            CREATE TRIGGER raw_events_no_update
            BEFORE UPDATE ON raw_provider_events
            BEGIN
                SELECT RAISE(ABORT, 'raw_provider_events is append-only');
            END
        """)
    with pytest.raises(ValueError, match="checksum mismatch"):
        verify_archive(path)


def test_verification_rejects_incomplete_database(tmp_path):
    path = tmp_path / "incomplete.db"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE unrelated (id INTEGER)")
    with pytest.raises(ValueError, match="missing raw_provider_events"):
        verify_archive(path)


def test_backup_and_restore_refuse_overwrite_and_same_path(tmp_path):
    store = RawEventStore(tmp_path / "source.db")
    append(store)
    with pytest.raises(ValueError, match="differ"):
        backup_archive(store, store.path)
    existing = tmp_path / "existing.db"
    existing.write_bytes(b"keep")
    with pytest.raises(FileExistsError):
        backup_archive(store, existing)
    assert existing.read_bytes() == b"keep"

    backup = tmp_path / "backup.db"
    backup_archive(store, backup)
    with pytest.raises(ValueError, match="differ"):
        restore_archive(backup, backup)
    with pytest.raises(FileExistsError):
        restore_archive(backup, existing)
    assert existing.read_bytes() == b"keep"


def test_backup_rejects_corrupted_source_and_leaves_no_partial_destination(tmp_path):
    store = RawEventStore(tmp_path / "source.db")
    event_id = append(store)
    with sqlite3.connect(store.path) as db:
        db.execute("DROP TRIGGER raw_events_no_update")
        db.execute(
            "UPDATE raw_provider_events SET payload=? WHERE event_id=?",
            (b"corrupted", event_id),
        )
        db.execute("""
            CREATE TRIGGER raw_events_no_update
            BEFORE UPDATE ON raw_provider_events
            BEGIN
                SELECT RAISE(ABORT, 'raw_provider_events is append-only');
            END
        """)
    destination = tmp_path / "must-not-remain.db"
    # Backup itself may copy bytes; post-copy verification must fail closed.
    with pytest.raises(ValueError, match="checksum mismatch"):
        backup_archive(store, destination)
    assert not destination.exists()


class JsonNormalizer:
    def normalize(self, payload):
        return NormalizedQuote(
            provider="provider-a",
            feed_id="feed-spot-1",
            instrument=payload["instrument"],
            source_timestamp=datetime.fromisoformat(payload["source_timestamp"]),
            received_at=datetime.fromisoformat(payload["received_at"]),
            bid=Decimal(payload["bid"]),
            ask=Decimal(payload["ask"]),
            sequence_id=payload.get("sequence_id"),
        )


def test_restored_archive_replays_into_fresh_market_state(tmp_path):
    store = RawEventStore(tmp_path / "source.db")
    start = datetime(2026, 1, 1, tzinfo=UTC)
    for index in range(3):
        stamp = start + timedelta(milliseconds=index * 250)
        payload = json.dumps({
            "instrument": "XAUUSD",
            "source_timestamp": stamp.isoformat(),
            "received_at": stamp.isoformat(),
            "bid": f"{2000 + index * 0.1:.2f}",
            "ask": f"{2000.2 + index * 0.1:.2f}",
            "sequence_id": str(index),
        }, separators=(",", ":")).encode()
        store.append(
            provider="provider-a",
            feed_id="feed-spot-1",
            instrument="XAUUSD",
            market_type="spot_otc",
            received_at=stamp,
            source_timestamp=stamp,
            content_type="application/json",
            payload=payload,
            rights_status="research_approved",
            rights_evidence_ref="restore-replay-rights",
        )

    backup = tmp_path / "backup.db"
    backup_archive(store, backup)
    restored_path = tmp_path / "restored.db"
    restore_archive(backup, restored_path)

    restored = RawEventStore(restored_path)
    aggregator = OneSecondAggregator()
    replay = replay_feed(
        restored,
        provider="provider-a",
        feed_id="feed-spot-1",
        normalizer=JsonNormalizer(),
        aggregator=aggregator,
        batch_size=1,
    )

    assert replay.archived_events == 3
    assert replay.restored_quotes == 3
    assert replay.rejected_events == 0
    snapshot = aggregator.snapshot(
        "provider-a",
        "feed-spot-1",
        start,
        created_at=start + timedelta(seconds=1),
    )
    assert snapshot.event_count == 3
    assert snapshot.last_bid == Decimal("2000.20")
