from datetime import datetime, timedelta, timezone
import hashlib
import sqlite3

import pytest

from app.data.macro_context_archive import MacroContextArchive
from app.intelligence.macro_driver_context import MacroDriverObservation
from app.intelligence.macro_event_context import MacroCalendarEvent, MacroEventCalendar

UTC = timezone.utc
T0 = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)


def driver(second, value, *, received=None):
    return MacroDriverObservation(
        provider="rates-vendor", feed_id="macro-1", instrument="DXY",
        driver_kind="dxy", source_timestamp=T0 + timedelta(seconds=second),
        received_at=T0 + timedelta(seconds=received if received is not None else second, milliseconds=100),
        value=value, unit="index_points", rights_status="research_approved",
        rights_evidence_ref="approved-grant-1",
    )


def calendar_event(event_id, *, scheduled=30, received=-60, published=None):
    return MacroCalendarEvent(
        provider="calendar-vendor", event_id=event_id, region="US",
        category="central_bank", title="Policy rate decision",
        scheduled_at=T0 + timedelta(seconds=scheduled),
        published_at=T0 + timedelta(seconds=published) if published is not None else None,
        received_at=T0 + timedelta(seconds=received), importance="high",
        rights_status="research_approved", rights_evidence_ref="approved-calendar-1",
    )


def test_driver_archive_survives_restart_and_reconstructs_causal_context(tmp_path):
    path = tmp_path / "macro.sqlite"
    store = MacroContextArchive(path)
    first = store.append_driver(driver(0, "100"), raw_payload=b'{"dxy":"100"}')
    store.append_driver(driver(10, "101"), raw_payload=b'{"dxy":"101"}')
    reopened = MacroContextArchive(path)
    assert reopened.verify_event(first)
    context = reopened.load_driver_context(
        event_time=T0 + timedelta(seconds=10),
        availability_time=T0 + timedelta(seconds=11),
        lookback=timedelta(seconds=30),
    )
    snapshot = context.snapshot(
        event_time=T0 + timedelta(seconds=10),
        availability_time=T0 + timedelta(seconds=11),
        lookback=timedelta(seconds=30),
    )
    assert snapshot.features[0].status == "READY"
    assert snapshot.features[0].change == pytest.approx(1.0)
    assert reopened.integrity_check() == ("ok",)


def test_driver_reconstruction_excludes_future_and_late_events(tmp_path):
    store = MacroContextArchive(tmp_path / "causal.sqlite")
    store.append_driver(driver(0, "100"), raw_payload=b"base")
    store.append_driver(driver(10, "101", received=20), raw_payload=b"late")
    store.append_driver(driver(12, "102"), raw_payload=b"future")
    context = store.load_driver_context(
        event_time=T0 + timedelta(seconds=10),
        availability_time=T0 + timedelta(seconds=11),
        lookback=timedelta(seconds=30),
    )
    snap = context.snapshot(event_time=T0 + timedelta(seconds=10),
                            availability_time=T0 + timedelta(seconds=11),
                            lookback=timedelta(seconds=30))
    assert snap.features[0].latest_value == 100.0


def test_calendar_archive_replays_known_schedule_without_future_publication(tmp_path):
    store = MacroContextArchive(tmp_path / "calendar.sqlite")
    event_id = store.append_calendar(calendar_event("fomc-1", published=30),
                                     raw_payload=b"original-calendar-row")
    reopened = MacroContextArchive(tmp_path / "calendar.sqlite")
    events = reopened.load_calendar_events(availability_time=T0)
    snap = MacroEventCalendar().snapshot(
        events, event_time=T0, availability_time=T0 + timedelta(seconds=10))
    assert len(snap.events) == 1
    assert snap.events[0].published is False
    assert reopened.verify_event(event_id)


def test_duplicate_identity_is_idempotent_but_conflicting_bytes_fail(tmp_path):
    store = MacroContextArchive(tmp_path / "identity.sqlite")
    obs = driver(0, "100")
    first = store.append_driver(obs, raw_payload=b"same")
    assert store.append_driver(obs, raw_payload=b"same") == first
    with pytest.raises(ValueError, match="conflicting"):
        store.append_driver(obs, raw_payload=b"different")


def test_unapproved_rights_and_invalid_payload_fail_closed(tmp_path):
    store = MacroContextArchive(tmp_path / "rights.sqlite")
    with pytest.raises(PermissionError):
        store._append(event_type="driver", provider="p", feed_id="f", instrument="i",
                      source_key="k", source_timestamp=T0, received_at=T0, normalized={},
                      raw_payload=b"x", rights_status="pending", rights_evidence_ref="e",
                      retention_expires_at=None)
    with pytest.raises(ValueError, match="original non-empty"):
        store.append_driver(driver(0, "100"), raw_payload=b"")


def test_expiry_purge_is_audited_and_unexpired_rows_remain(tmp_path):
    store = MacroContextArchive(tmp_path / "retention.sqlite")
    expired = store.append_driver(driver(0, "100"), raw_payload=b"expired",
                                  retention_expires_at=T0 + timedelta(seconds=1))
    active = store.append_driver(driver(1, "101"), raw_payload=b"active",
                                 retention_expires_at=T0 + timedelta(days=1))
    assert store.purge_expired(as_of=T0 + timedelta(seconds=1)) == (expired,)
    assert store.verify_event(active)
    with sqlite3.connect(store.path) as db:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute("DELETE FROM macro_context_events WHERE event_id=?", (active,))



def test_driver_replay_rejects_oversized_window_instead_of_truncating(tmp_path):
    store = MacroContextArchive(tmp_path / "capacity.sqlite")
    for second in range(3):
        store.append_driver(driver(second, str(100 + second)),
                            raw_payload=f"row-{second}".encode())
    with pytest.raises(ValueError, match="exceeds configured capacity"):
        store.load_driver_context(
            event_time=T0 + timedelta(seconds=3),
            availability_time=T0 + timedelta(seconds=4),
            lookback=timedelta(seconds=10),
            max_streams=1,
            max_observations_per_stream=2,
        )


def test_driver_replay_rejects_naive_clock_values(tmp_path):
    store = MacroContextArchive(tmp_path / "naive.sqlite")
    with pytest.raises(ValueError, match="timezone-aware"):
        store.load_driver_context(
            event_time=datetime(2026, 12, 12, 12, 0),
            availability_time=T0,
            lookback=timedelta(seconds=10),
        )
