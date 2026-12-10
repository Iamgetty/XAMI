import hashlib
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.data.raw_event_store import RawEventStore

UTC = timezone.utc


def append(store, **overrides):
    values = {
        "provider": "provider-a",
        "feed_id": "feed-spot-1",
        "instrument": "XAUUSD",
        "market_type": "spot_otc",
        "received_at": datetime(2026, 1, 1, tzinfo=UTC),
        "source_timestamp": datetime(2026, 1, 1, tzinfo=UTC),
        "content_type": "application/json",
        "payload": b'{"symbol":"XAUUSD","bid":"2000.10","ask":"2000.20"}',
        "rights_status": "research_approved",
        "rights_evidence_ref": "rights-review-2026-001",
    }
    values.update(overrides)
    return store.append(**values)


def test_append_preserves_exact_bytes_and_provenance(tmp_path):
    store = RawEventStore(tmp_path / "raw.db")
    payload = b' { "bid" : "2000.10", "ask":"2000.20" }\n'
    event_id = append(store, payload=payload)
    event = list(store.iter_events("provider-a", "feed-spot-1"))[0]
    assert event.event_id == event_id
    assert event.payload == payload
    assert event.sha256 == hashlib.sha256(payload).hexdigest()
    assert event.rights_evidence_ref == "rights-review-2026-001"
    assert store.verify_event(event_id)


def test_same_bytes_without_explicit_event_id_are_distinct_events(tmp_path):
    store = RawEventStore(tmp_path / "raw.db")
    first = append(store)
    second = append(store)
    assert first != second
    assert len(list(store.iter_events("provider-a", "feed-spot-1"))) == 2


def test_explicit_source_event_id_is_idempotent_but_payload_conflict_fails(tmp_path):
    store = RawEventStore(tmp_path / "raw.db")
    first = append(store, source_event_id="evt-001")
    assert append(store, source_event_id="evt-001") == first
    with pytest.raises(ValueError, match="different payload"):
        append(store, source_event_id="evt-001", payload=b"different")


def test_pending_or_rejected_rights_are_blocked(tmp_path):
    store = RawEventStore(tmp_path / "raw.db")
    for status in ("pending_review", "rejected"):
        with pytest.raises(PermissionError, match="approved dataset rights"):
            append(store, rights_status=status)


@pytest.mark.parametrize("instrument", ["GC", "GOLD", "XAUUSD-FUT", "XAUUSD_CFD"])
def test_other_instruments_are_rejected(tmp_path, instrument):
    store = RawEventStore(tmp_path / "raw.db")
    with pytest.raises(ValueError, match="exactly XAUUSD"):
        append(store, instrument=instrument)


def test_naive_timestamps_are_rejected(tmp_path):
    store = RawEventStore(tmp_path / "raw.db")
    with pytest.raises(ValueError, match="timezone-aware"):
        append(store, received_at=datetime(2026, 1, 1))


def test_timestamps_are_normalized_to_utc(tmp_path):
    store = RawEventStore(tmp_path / "raw.db")
    offset = timezone(timedelta(hours=3))
    event_id = append(
        store,
        received_at=datetime(2026, 1, 1, 3, tzinfo=offset),
        source_timestamp=datetime(2026, 1, 1, 3, tzinfo=offset),
    )
    event = list(store.iter_events("provider-a", "feed-spot-1"))[0]
    assert event.event_id == event_id
    assert event.received_at == datetime(2026, 1, 1, tzinfo=UTC)
    assert event.source_timestamp == datetime(2026, 1, 1, tzinfo=UTC)


def test_payload_must_be_bytes_nonempty_and_within_limit(tmp_path):
    store = RawEventStore(tmp_path / "raw.db", max_payload_bytes=8)
    with pytest.raises(TypeError, match="original bytes"):
        append(store, payload="not bytes")
    with pytest.raises(ValueError, match="must not be empty"):
        append(store, payload=b"")
    with pytest.raises(ValueError, match="max_payload_bytes"):
        append(store, payload=b"012345678")


def test_provider_feeds_are_isolated(tmp_path):
    store = RawEventStore(tmp_path / "raw.db")
    append(store, provider="provider-a", feed_id="feed-1")
    append(store, provider="provider-b", feed_id="feed-1")
    assert len(list(store.iter_events("provider-a", "feed-1"))) == 1
    assert len(list(store.iter_events("provider-b", "feed-1"))) == 1


def test_checksum_detects_payload_tampering(tmp_path):
    path = tmp_path / "raw.db"
    store = RawEventStore(path)
    event_id = append(store)
    with sqlite3.connect(path) as db:
        # Simulate external file-level tampering after deliberately removing
        # the application-level immutability guard.
        db.execute("DROP TRIGGER raw_events_no_update")
        db.execute("UPDATE raw_provider_events SET payload = ? WHERE event_id = ?", (b"tampered", event_id))
    assert not store.verify_event(event_id)


def test_missing_event_verification_fails_closed(tmp_path):
    store = RawEventStore(tmp_path / "raw.db")
    with pytest.raises(KeyError, match="not found"):
        store.verify_event(999)



def test_iter_events_streams_in_order_across_small_batches(tmp_path):
    store = RawEventStore(tmp_path / "raw.db")
    for index in range(5):
        append(
            store,
            received_at=datetime(2026, 1, 1, tzinfo=UTC) + timedelta(milliseconds=index),
            payload=f"event-{index}".encode(),
        )
    events = list(store.iter_events("provider-a", "feed-spot-1", batch_size=2))
    assert [event.payload for event in events] == [
        b"event-0", b"event-1", b"event-2", b"event-3", b"event-4"
    ]


@pytest.mark.parametrize("batch_size", [0, -1, True, 1.5])
def test_iter_events_rejects_invalid_batch_size(tmp_path, batch_size):
    store = RawEventStore(tmp_path / "raw.db")
    with pytest.raises(ValueError, match="batch_size must be a positive integer"):
        list(store.iter_events("provider-a", "feed-spot-1", batch_size=batch_size))


def test_sqlite_archive_uses_full_wal_durability_settings(tmp_path):
    store = RawEventStore(tmp_path / "durable.db")
    status = store.durability_status()
    assert status == {
        "journal_mode": "wal",
        "synchronous": 2,
        "busy_timeout_ms": 30_000,
    }
    assert store.integrity_check() == ("ok",)
    result = store.checkpoint_wal(mode="PASSIVE")
    assert len(result) == 3


def test_committed_event_survives_abrupt_process_exit(tmp_path):
    database = tmp_path / "crash-committed.db"
    script = """
import os, sys
from datetime import datetime, timezone
from app.data.raw_event_store import RawEventStore
store = RawEventStore(sys.argv[1])
store.append(
    provider="provider-a", feed_id="feed-spot-1", instrument="XAUUSD",
    market_type="spot_otc", received_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    payload=b'{"bid":"2000.10","ask":"2000.20"}',
    rights_status="research_approved", rights_evidence_ref="crash-test-rights",
)
os._exit(23)
"""
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run([sys.executable, "-c", script, str(database)], cwd=root)
    assert result.returncode == 23

    reopened = RawEventStore(database)
    events = list(reopened.iter_events("provider-a", "feed-spot-1"))
    assert len(events) == 1
    assert events[0].payload == b'{"bid":"2000.10","ask":"2000.20"}'
    assert reopened.verify_event(events[0].event_id)
    assert reopened.integrity_check() == ("ok",)


def test_uncommitted_archive_mutation_rolls_back_after_abrupt_exit(tmp_path):
    database = tmp_path / "crash-uncommitted.db"
    store = RawEventStore(database)
    event_id = append(store, payload=b'{"bid":"2000.10","ask":"2000.20"}')
    script = """
import os, sys
from app.data.raw_event_store import RawEventStore
store = RawEventStore(sys.argv[1])
db = store._connect()
db.execute("DROP TRIGGER raw_events_no_update")
db.execute("BEGIN IMMEDIATE")
db.execute("UPDATE raw_provider_events SET payload = ? WHERE event_id = ?",
           (b"partial-corruption", int(sys.argv[2])))
os._exit(24)
"""
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run([sys.executable, "-c", script, str(database), str(event_id)], cwd=root)
    assert result.returncode == 24

    reopened = RawEventStore(database)
    event = list(reopened.iter_events("provider-a", "feed-spot-1"))[0]
    assert event.payload == b'{"bid":"2000.10","ask":"2000.20"}'
    assert reopened.verify_event(event_id)
    assert reopened.integrity_check() == ("ok",)


def test_wal_checkpoint_rejects_untrusted_mode_string(tmp_path):
    store = RawEventStore(tmp_path / "wal-mode.db")
    with pytest.raises(ValueError, match="WAL checkpoint mode"):
        store.checkpoint_wal(mode="PASSIVE); DROP TABLE raw_provider_events; --")


def test_raw_archive_rejects_updates_and_deletes(tmp_path):
    path = tmp_path / "immutable.db"
    store = RawEventStore(path)
    event_id = append(store)
    with sqlite3.connect(path) as db:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute(
                "UPDATE raw_provider_events SET payload = ? WHERE event_id = ?",
                (b"replacement", event_id),
            )
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute("DELETE FROM raw_provider_events WHERE event_id = ?", (event_id,))
    assert store.verify_event(event_id)
    assert len(list(store.iter_events("provider-a", "feed-spot-1"))) == 1


def test_archive_initialization_repairs_missing_immutability_triggers(tmp_path):
    path = tmp_path / "trigger-repair.db"
    store = RawEventStore(path)
    event_id = append(store)
    with sqlite3.connect(path) as db:
        db.execute("DROP TRIGGER raw_events_no_update")
    reopened = RawEventStore(path)
    with sqlite3.connect(path) as db:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute(
                "UPDATE raw_provider_events SET payload = ? WHERE event_id = ?",
                (b"changed", event_id),
            )
    assert reopened.verify_event(event_id)
