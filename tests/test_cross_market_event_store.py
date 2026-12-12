from datetime import datetime, timedelta, timezone
import hashlib
import sqlite3

import pytest

from app.data.cross_market_event_store import CrossMarketEventStore
from app.data.raw_event_store import RawEventStore
from app.intelligence.cross_market import GoldMarketObservation

UTC = timezone.utc
T0 = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


def observation(i=0, *, provider="vendor-a", feed="feed-a", instrument="XAUUSD",
                market_type="broker_cfd", contract_month=None, price="2000.00",
                rights_status="research_approved"):
    at = T0 + timedelta(seconds=i)
    return GoldMarketObservation(
        provider=provider, feed_id=feed, instrument=instrument,
        market_type=market_type, contract_month=contract_month,
        source_timestamp=at, received_at=at + timedelta(milliseconds=40),
        bid=price, ask=str(float(price) + 0.1), currency="USD",
        quote_unit="USD/oz", rights_status=rights_status,
        rights_evidence_ref="vendor-terms-review-2026-01",
    )


def test_persists_exact_payload_and_normalized_provenance_across_restart(tmp_path):
    path = tmp_path / "research.sqlite"
    store = CrossMarketEventStore(path)
    raw = b' { "symbol":"XAUUSD", "bid":"2000.00", "ask":"2000.10" }\n'
    event_id = store.append(observation(), payload=raw, content_type="application/json")
    reopened = CrossMarketEventStore(path)
    event, = list(reopened.iter_events_after_id("vendor-a", "feed-a"))
    assert event.event_id == event_id
    assert event.payload == raw
    assert event.sha256 == hashlib.sha256(raw).hexdigest()
    assert event.observation.bid.as_tuple() == observation().bid.as_tuple()
    assert event.observation.rights_evidence_ref == "vendor-terms-review-2026-01"
    assert reopened.verify_event(event_id)
    assert reopened.integrity_check() == ("ok",)


def test_legacy_xauusd_archive_and_cross_market_archive_share_database_safely(tmp_path):
    path = tmp_path / "shared.sqlite"
    legacy = RawEventStore(path)
    legacy.append(
        provider="exness", feed_id="mt5", instrument="XAUUSD", market_type="broker_cfd",
        source_timestamp=T0, received_at=T0, payload=b"legacy-event",
        rights_status="research_approved", rights_evidence_ref="legacy-rights",
    )
    cross = CrossMarketEventStore(path)
    cross.append(observation(market_type="gold_etf", instrument="GLD"), payload=b"etf-event")
    assert len(list(legacy.iter_events("exness", "mt5"))) == 1
    assert len(list(cross.iter_events_after_id("vendor-a", "feed-a"))) == 1


def test_futures_contract_months_are_retained_as_separate_streams(tmp_path):
    store = CrossMarketEventStore(tmp_path / "futures.sqlite")
    dec = observation(instrument="GCZ26", market_type="gold_future", contract_month="2026-12")
    feb = observation(instrument="GCG27", market_type="gold_future", contract_month="2027-02")
    store.append(dec, payload=b"dec")
    store.append(feb, payload=b"feb")
    events = list(store.iter_events_after_id("vendor-a", "feed-a"))
    assert [e.observation.contract_month for e in events] == ["2026-12", "2027-02"]
    assert [e.observation.instrument for e in events] == ["GCZ26", "GCG27"]


def test_provider_feed_and_instrument_are_not_blended(tmp_path):
    store = CrossMarketEventStore(tmp_path / "streams.sqlite")
    store.append(observation(), payload=b"cfd")
    store.append(observation(provider="spot-vendor", feed="spot", market_type="spot_otc"),
                 payload=b"spot")
    store.append(observation(instrument="GLD", market_type="gold_etf"), payload=b"etf")
    assert len(list(store.iter_events_after_id("vendor-a", "feed-a"))) == 2
    assert len(list(store.iter_events_after_id("spot-vendor", "spot"))) == 1


def test_explicit_source_event_id_is_idempotent_and_conflicts_fail(tmp_path):
    store = CrossMarketEventStore(tmp_path / "identity.sqlite")
    first = store.append(observation(), payload=b"tick-1", source_event_id="evt-1")
    assert store.append(observation(), payload=b"tick-1", source_event_id="evt-1") == first
    with pytest.raises(ValueError, match="conflicting event data"):
        store.append(observation(price="2001.00"), payload=b"tick-1", source_event_id="evt-1")


def test_identical_payload_without_provider_event_id_remains_distinct(tmp_path):
    store = CrossMarketEventStore(tmp_path / "duplicates.sqlite")
    first = store.append(observation(), payload=b"same")
    second = store.append(observation(), payload=b"same")
    assert first != second
    assert len(list(store.iter_events_after_id("vendor-a", "feed-a"))) == 2


def test_concurrent_provider_event_retries_resolve_to_one_archived_row(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    store = CrossMarketEventStore(tmp_path / "concurrent-identity.sqlite")
    event = observation()
    barrier = Barrier(8)

    def append_same_event(_):
        barrier.wait(timeout=5)
        return store.append(event, payload=b"same-provider-event", source_event_id="evt-concurrent")

    with ThreadPoolExecutor(max_workers=8) as pool:
        event_ids = list(pool.map(append_same_event, range(8)))

    assert len(set(event_ids)) == 1
    rows = list(store.iter_events_after_id("vendor-a", "feed-a"))
    assert len(rows) == 1
    assert rows[0].source_event_id == "evt-concurrent"


def test_late_arrival_is_retained_in_append_order_not_silently_reordered(tmp_path):
    store = CrossMarketEventStore(tmp_path / "late.sqlite")
    later = store.append(observation(2), payload=b"later")
    earlier = store.append(observation(1), payload=b"late-arrival")
    events = list(store.iter_events_after_id("vendor-a", "feed-a"))
    assert [e.event_id for e in events] == [later, earlier]
    assert [e.observation.source_timestamp for e in events] == [T0 + timedelta(seconds=2), T0 + timedelta(seconds=1)]
    resumed, = list(store.iter_events_after_id("vendor-a", "feed-a", event_id=later))
    assert resumed.event_id == earlier


def test_rights_gate_and_observation_validation_are_enforced_before_storage(tmp_path):
    store = CrossMarketEventStore(tmp_path / "rights.sqlite")
    with pytest.raises(PermissionError):
        observation(rights_status="pending")
    with pytest.raises(ValueError, match="contract_month"):
        GoldMarketObservation(
            provider="p", feed_id="f", instrument="GCZ26", market_type="gold_future",
            source_timestamp=T0, received_at=T0, bid=2000, ask=2001,
            currency="USD", quote_unit="USD/oz", rights_status="research_approved",
            rights_evidence_ref="rights",
        )
    assert list(store.iter_events_after_id("vendor-a", "feed-a")) == []


def test_payload_contract_and_size_limit_fail_closed(tmp_path):
    store = CrossMarketEventStore(tmp_path / "payload.sqlite", max_payload_bytes=4)
    with pytest.raises(TypeError, match="original bytes"):
        store.append(observation(), payload="not-bytes")
    with pytest.raises(ValueError, match="must not be empty"):
        store.append(observation(), payload=b"")
    with pytest.raises(ValueError, match="max_payload_bytes"):
        store.append(observation(), payload=b"12345")


def test_archive_rows_are_append_only(tmp_path):
    path = tmp_path / "immutable.sqlite"
    store = CrossMarketEventStore(path)
    event_id = store.append(observation(), payload=b"immutable")
    with sqlite3.connect(path) as db:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute("UPDATE cross_market_raw_events SET payload=? WHERE event_id=?",
                       (b"changed", event_id))
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute("DELETE FROM cross_market_raw_events WHERE event_id=?", (event_id,))
    assert store.verify_event(event_id)


def test_event_store_does_not_require_or_fake_exness_contract_identity(tmp_path):
    store = CrossMarketEventStore(tmp_path / "instruments.sqlite")
    store.append(observation(instrument="GCZ26", market_type="gold_future",
                             contract_month="2026-12"), payload=b"future")
    store.append(observation(instrument="GLD", market_type="gold_etf"), payload=b"etf")
    assert {e.observation.instrument for e in store.iter_events_after_id("vendor-a", "feed-a")} == {"GCZ26", "GLD"}


def test_retention_purge_removes_only_expired_payloads_and_keeps_audit(tmp_path):
    store = CrossMarketEventStore(tmp_path / "retention.sqlite")
    expired = store.append(
        observation(), payload=b"expired-payload",
        retention_expires_at=T0 + timedelta(days=1),
    )
    active = store.append(
        observation(i=1), payload=b"active-payload",
        retention_expires_at=T0 + timedelta(days=2),
    )
    legacy_without_deadline = store.append(observation(i=2), payload=b"no-deadline")
    assert store.purge_expired(as_of=T0 + timedelta(days=1)) == (expired,)
    remaining = [event.event_id for event in store.iter_events_after_id("vendor-a", "feed-a")]
    assert remaining == [active, legacy_without_deadline]
    audit, = store.retention_purge_audit()
    assert audit["event_id"] == expired
    assert audit["payload_sha256"] == hashlib.sha256(b"expired-payload").hexdigest()
    assert store.integrity_check() == ("ok",)


def test_append_many_rolls_back_entire_batch_on_conflicting_source_id(tmp_path):
    store = CrossMarketEventStore(tmp_path / "atomic-batch.sqlite")
    existing = store.append(observation(), payload=b"original", source_event_id="evt-1")
    with pytest.raises(ValueError, match="conflicting event data"):
        store.append_many((
            {"observation": observation(i=1), "payload": b"new-row"},
            {"observation": observation(price="2001.00"), "payload": b"conflict",
             "source_event_id": "evt-1"},
        ))
    rows = list(store.iter_events_after_id("vendor-a", "feed-a"))
    assert [row.event_id for row in rows] == [existing]


def test_retention_purge_is_idempotent_and_unexpired_events_remain_immutable(tmp_path):
    store = CrossMarketEventStore(tmp_path / "retention-idempotent.sqlite")
    event_id = store.append(
        observation(), payload=b"not-yet-expired",
        retention_expires_at=T0 + timedelta(days=2),
    )
    assert store.purge_expired(as_of=T0 + timedelta(days=1)) == ()
    assert store.purge_expired(as_of=T0 + timedelta(days=1)) == ()
    with sqlite3.connect(store.path) as db:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute("DELETE FROM cross_market_raw_events WHERE event_id=?", (event_id,))
    assert store.verify_event(event_id)


def test_source_window_can_be_pinned_to_a_snapshot_high_watermark(tmp_path):
    store = CrossMarketEventStore(tmp_path / "snapshot-window.sqlite")
    first = store.append(observation(i=0), payload=b"first")
    watermark = store.stream_high_watermark("vendor-a", "feed-a")
    second = store.append(observation(i=1), payload=b"second")
    rows = list(store.iter_events_in_source_window(
        "vendor-a", "feed-a", start=T0, end=T0 + timedelta(minutes=1),
        max_event_id=watermark,
    ))
    assert [row.event_id for row in rows] == [first]
    assert second > watermark


def test_source_window_rejects_invalid_snapshot_high_watermark(tmp_path):
    store = CrossMarketEventStore(tmp_path / "snapshot-validation.sqlite")
    with pytest.raises(ValueError, match="max_event_id"):
        list(store.iter_events_in_source_window(
            "vendor-a", "feed-a", start=T0, end=T0 + timedelta(minutes=1),
            max_event_id=True,
        ))
