import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from decimal import Decimal

import pytest

from app.data.bounded_quote_processor import EventQueueFull
from app.data.continuous_stream import ContinuousXAUUSDStream
from app.data.feed_health import FeedHealthStatus
from app.data.one_second_aggregator import OneSecondAggregator
from app.data.quote_contract import NormalizedQuote
from app.data.raw_event_store import RawEventStore

UTC = timezone.utc
T0 = datetime(2026, 4, 1, 12, 0, 0, 123456, tzinfo=UTC)


class JsonNormalizer:
    def __init__(self, provider, feed_id):
        self.provider = provider
        self.feed_id = feed_id

    def normalize(self, payload):
        return NormalizedQuote(
            provider=self.provider,
            feed_id=self.feed_id,
            instrument=payload["instrument"],
            source_timestamp=datetime.fromisoformat(payload["source_timestamp"]),
            received_at=datetime.fromisoformat(payload["received_at"]),
            bid=Decimal(payload["bid"]),
            ask=Decimal(payload["ask"]),
            sequence_id=payload.get("sequence_id"),
        )


def make_payload(received, *, bid="2000.10", ask="2000.20", instrument="XAUUSD"):
    return json.dumps({
        "instrument": instrument,
        "source_timestamp": (received - timedelta(milliseconds=20)).isoformat(),
        "received_at": received.isoformat(),
        "bid": bid,
        "ask": ask,
        "sequence_id": f"seq-{received.isoformat()}",
    }, separators=(",", ":")).encode()


def build(tmp_path, *, queue_capacity=10, max_feeds=4, aggregator=None):
    archive = RawEventStore(tmp_path / "stream.sqlite")
    stream = ContinuousXAUUSDStream(
        archive=archive,
        queue_capacity=queue_capacity,
        max_feeds=max_feeds,
        aggregator=aggregator,
    )
    stream.register_feed(
        provider="broker-a",
        feed_id="spot-gold",
        normalizer=JsonNormalizer("broker-a", "spot-gold"),
        market_type="spot_otc",
        rights_status="research_approved",
        rights_evidence_ref="approved-data-contract",
    )
    stream.recover()
    return archive, stream


def test_stream_coordinates_raw_archive_queue_health_and_snapshot(tmp_path):
    archive, stream = build(tmp_path)
    result = stream.ingest(
        "broker-a", "spot-gold", make_payload(T0), received_at=T0
    )

    assert result.raw_event_id == 1
    assert stream.queue_stats().pending == 1
    assert stream.feed_health(
        "broker-a", "spot-gold", now=T0
    ).status is FeedHealthStatus.HEALTHY

    stored = list(archive.iter_events("broker-a", "spot-gold"))
    assert len(stored) == 1
    assert stored[0].payload == make_payload(T0)

    assert stream.process_pending() == 1
    snap = stream.snapshot(
        "broker-a", "spot-gold",
        T0.replace(microsecond=0),
        created_at=T0.replace(microsecond=0) + timedelta(seconds=1),
    )
    assert snap.event_count == 1
    assert stream.stats().queue.processed == 1


def test_stream_feed_isolation_with_shared_bounded_queue(tmp_path):
    archive = RawEventStore(tmp_path / "stream.sqlite")
    stream = ContinuousXAUUSDStream(archive=archive, queue_capacity=4, max_feeds=2)
    for provider, feed in (("broker-a", "gold-a"), ("broker-b", "gold-b")):
        stream.register_feed(
            provider=provider,
            feed_id=feed,
            normalizer=JsonNormalizer(provider, feed),
            market_type="spot_otc",
            rights_status="research_approved",
            rights_evidence_ref="approved-data-contract",
        )
    stream.recover()
    stream.ingest("broker-a", "gold-a", make_payload(T0), received_at=T0)
    later = T0 + timedelta(milliseconds=1)
    stream.ingest("broker-b", "gold-b", make_payload(later), received_at=later)
    assert stream.process_pending() == 2

    a = stream.snapshot(
        "broker-a", "gold-a", T0.replace(microsecond=0),
        created_at=T0.replace(microsecond=0) + timedelta(seconds=1),
    )
    b = stream.snapshot(
        "broker-b", "gold-b", T0.replace(microsecond=0),
        created_at=T0.replace(microsecond=0) + timedelta(seconds=1),
    )
    assert a.event_count == b.event_count == 1
    assert stream.registered_feeds() == (("broker-a", "gold-a"), ("broker-b", "gold-b"))


def test_queue_full_still_archives_raw_and_observes_provider_delivery(tmp_path):
    archive, stream = build(tmp_path, queue_capacity=1)
    stream.ingest("broker-a", "spot-gold", make_payload(T0), received_at=T0)
    later = T0 + timedelta(milliseconds=1)

    with pytest.raises(EventQueueFull):
        stream.ingest(
            "broker-a", "spot-gold", make_payload(later), received_at=later
        )

    events = list(archive.iter_events("broker-a", "spot-gold"))
    assert len(events) == 2
    assert events[1].payload == make_payload(later)
    assert stream.queue_stats().pending == 1
    assert stream.queue_stats().rejected_full == 1
    assert stream.feed_health(
        "broker-a", "spot-gold", now=later
    ).observed_events == 2


def test_stream_requires_explicit_registration_and_bounds_feed_count(tmp_path):
    archive = RawEventStore(tmp_path / "stream.sqlite")
    stream = ContinuousXAUUSDStream(archive=archive, max_feeds=1)
    stream.register_feed(
        provider="broker-a", feed_id="spot-gold",
        normalizer=JsonNormalizer("broker-a", "spot-gold"),
        market_type="spot_otc", rights_status="research_approved",
        rights_evidence_ref="approved-data-contract",
    )
    with pytest.raises(RuntimeError, match="capacity reached"):
        stream.register_feed(
            provider="broker-b",
            feed_id="another-gold-feed",
            normalizer=JsonNormalizer("broker-b", "another-gold-feed"),
            market_type="broker_cfd",
            rights_status="research_approved",
            rights_evidence_ref="approved-data-contract",
        )
    stream.recover()
    with pytest.raises(KeyError, match="must be registered"):
        stream.ingest("broker-b", "another-gold-feed", make_payload(T0), received_at=T0)
    assert stream.stats().registered_feeds == 1


def test_duplicate_registration_is_rejected(tmp_path):
    archive = RawEventStore(tmp_path / "duplicate.sqlite")
    stream = ContinuousXAUUSDStream(archive=archive)
    stream.register_feed(
        provider="broker-a", feed_id="spot-gold",
        normalizer=JsonNormalizer("broker-a", "spot-gold"),
        market_type="spot_otc", rights_status="research_approved",
        rights_evidence_ref="approved-data-contract",
    )
    with pytest.raises(ValueError, match="already registered"):
        stream.register_feed(
            provider="broker-a",
            feed_id="spot-gold",
            normalizer=JsonNormalizer("broker-a", "spot-gold"),
            market_type="spot_otc",
            rights_status="research_approved",
            rights_evidence_ref="approved-data-contract",
        )


def test_invalid_quote_is_archived_but_not_queued_or_counted_healthy(tmp_path):
    archive, stream = build(tmp_path)
    raw = make_payload(T0, instrument="GC")
    with pytest.raises(ValueError, match="exactly XAUUSD"):
        stream.ingest("broker-a", "spot-gold", raw, received_at=T0)
    assert len(list(archive.iter_events("broker-a", "spot-gold"))) == 1
    assert stream.queue_stats().pending == 0
    assert stream.feed_health(
        "broker-a", "spot-gold", now=T0
    ).observed_events == 0


def test_disconnect_signal_and_feed_health_are_exposed(tmp_path):
    _, stream = build(tmp_path)
    stream.ingest("broker-a", "spot-gold", make_payload(T0), received_at=T0)
    stream.mark_disconnected(
        "broker-a", "spot-gold", observed_at=T0 + timedelta(seconds=1)
    )
    health = stream.feed_health(
        "broker-a", "spot-gold", now=T0 + timedelta(seconds=1)
    )
    assert health.status is FeedHealthStatus.DISCONNECTED


@pytest.mark.parametrize("max_feeds", [0, -1, True, 1.5])
def test_stream_rejects_invalid_global_feed_capacity(tmp_path, max_feeds):
    archive = RawEventStore(tmp_path / "invalid-capacity.sqlite")
    with pytest.raises(ValueError, match="positive integer"):
        ContinuousXAUUSDStream(archive=archive, max_feeds=max_feeds)


def test_coordinator_owns_worker_start_stop_and_graceful_drain(tmp_path):
    _, stream = build(tmp_path)
    assert stream.worker_snapshot() is None

    stream.start_worker()
    assert stream.worker_snapshot().thread_alive

    stream.ingest("broker-a", "spot-gold", make_payload(T0), received_at=T0)
    with pytest.raises(RuntimeError, match="worker is active"):
        stream.process_pending()

    assert stream.stop_worker(drain=True, timeout=2)
    snapshot = stream.worker_snapshot()
    assert snapshot.state.value == "STOPPED"
    assert snapshot.processed_events == 1
    assert stream.queue_stats().pending == 0


def test_coordinator_worker_stop_without_drain_preserves_queue_for_restart(tmp_path):
    from threading import Event

    entered = Event()
    release = Event()

    class BlockingAggregator:
        def __init__(self):
            self.calls = 0

        def ingest(self, _quote):
            self.calls += 1
            if self.calls == 1:
                entered.set()
                assert release.wait(2)

    archive = RawEventStore(tmp_path / "blocking-stream.sqlite")
    stream = ContinuousXAUUSDStream(
        archive=archive,
        aggregator=BlockingAggregator(),
        worker_batch_size=1,
    )
    stream.register_feed(
        provider="broker-a",
        feed_id="spot-gold",
        normalizer=JsonNormalizer("broker-a", "spot-gold"),
        market_type="spot_otc",
        rights_status="research_approved",
        rights_evidence_ref="approved-data-contract",
    )
    stream.recover()
    # Queue both quotes before starting the consumer. Once the first is
    # in-flight, the second remains pending behind it.
    stream.ingest("broker-a", "spot-gold", make_payload(T0), received_at=T0)
    later = T0 + timedelta(milliseconds=1)
    stream.ingest("broker-a", "spot-gold", make_payload(later), received_at=later)
    stream.start_worker()
    assert entered.wait(2)

    # Request stop while the first downstream call is blocked. The worker must
    # finish that in-flight event, then exit without draining the second quote.
    assert not stream.stop_worker(drain=False, timeout=0)
    release.set()
    assert stream.stop_worker(drain=False, timeout=2)
    assert stream.queue_stats().pending == 1

    stream.start_worker()
    assert stream.stop_worker(drain=True, timeout=2)
    assert stream.worker_snapshot().processed_events == 2
    assert stream.queue_stats().pending == 0


def test_coordinator_stop_before_worker_start_is_safe(tmp_path):
    _, stream = build(tmp_path)
    assert stream.stop_worker(drain=True, timeout=1)
    assert stream.worker_snapshot() is None


def test_coordinator_rejects_manual_drain_while_worker_is_active(tmp_path):
    _, stream = build(tmp_path)
    stream.start_worker()
    try:
        with pytest.raises(RuntimeError, match="worker is active"):
            stream.process_pending()
    finally:
        assert stream.stop_worker(drain=True, timeout=2)


def test_recovery_rebuilds_prior_archive_before_live_ingestion(tmp_path):
    from app.data.continuous_stream import RecoveryState

    archive = RawEventStore(tmp_path / "restart.sqlite")
    earlier = T0 - timedelta(seconds=1)
    archived_payload = make_payload(earlier)
    archive.append(
        provider="broker-a", feed_id="spot-gold", instrument="XAUUSD",
        market_type="spot_otc", received_at=earlier, payload=archived_payload,
        rights_status="research_approved", rights_evidence_ref="approved-data-contract",
    )
    stream = ContinuousXAUUSDStream(archive=archive)
    stream.register_feed(
        provider="broker-a", feed_id="spot-gold",
        normalizer=JsonNormalizer("broker-a", "spot-gold"),
        market_type="spot_otc", rights_status="research_approved",
        rights_evidence_ref="approved-data-contract",
    )

    assert stream.recovery_state() is RecoveryState.REQUIRED
    with pytest.raises(RuntimeError, match="recovery must complete"):
        stream.ingest("broker-a", "spot-gold", make_payload(T0), received_at=T0)
    with pytest.raises(RuntimeError, match="recovery must complete"):
        stream.start_worker()
    with pytest.raises(RuntimeError, match="recovery must complete"):
        stream.process_pending()

    reports = stream.recover(batch_size=1)
    assert reports[("broker-a", "spot-gold")].restored_quotes == 1
    assert stream.recovery_state() is RecoveryState.READY
    # Historical quote is reconstructed; live quote is then admitted normally.
    stream.ingest("broker-a", "spot-gold", make_payload(T0), received_at=T0)
    assert stream.process_pending() == 1
    snapshot = stream.snapshot(
        "broker-a", "spot-gold", earlier.replace(microsecond=0),
        created_at=earlier.replace(microsecond=0) + timedelta(seconds=1),
    )
    assert snapshot.event_count == 1


def test_recovery_fails_closed_on_bad_archive_and_never_activates(tmp_path):
    from app.data.continuous_stream import RecoveryState, StreamRecoveryError

    archive = RawEventStore(tmp_path / "bad-restart.sqlite")
    archive.append(
        provider="broker-a", feed_id="spot-gold", instrument="XAUUSD",
        market_type="spot_otc", received_at=T0, payload=b"{bad-json",
        rights_status="research_approved", rights_evidence_ref="approved-data-contract",
    )
    stream = ContinuousXAUUSDStream(archive=archive)
    stream.register_feed(
        provider="broker-a", feed_id="spot-gold",
        normalizer=JsonNormalizer("broker-a", "spot-gold"),
        market_type="spot_otc", rights_status="research_approved",
        rights_evidence_ref="approved-data-contract",
    )

    with pytest.raises(StreamRecoveryError) as error:
        stream.recover()
    assert error.value.reports[("broker-a", "spot-gold")].rejected_event_ids == (1,)
    assert stream.recovery_state() is RecoveryState.FAILED
    with pytest.raises(RuntimeError, match="recovery must complete"):
        stream.ingest("broker-a", "spot-gold", make_payload(T0), received_at=T0)
    with pytest.raises(RuntimeError, match="only run once"):
        stream.recover()


def test_recovery_requires_fresh_empty_queue_and_all_feed_registration_first(tmp_path):
    archive = RawEventStore(tmp_path / "recovery-order.sqlite")
    stream = ContinuousXAUUSDStream(archive=archive)
    with pytest.raises(RuntimeError, match="register at least one"):
        stream.recover()
    stream.register_feed(
        provider="broker-a", feed_id="spot-gold",
        normalizer=JsonNormalizer("broker-a", "spot-gold"),
        market_type="spot_otc", rights_status="research_approved",
        rights_evidence_ref="approved-data-contract",
    )
    stream.recover()
    with pytest.raises(RuntimeError, match="before recovery"):
        stream.register_feed(
            provider="broker-b", feed_id="another-gold",
            normalizer=JsonNormalizer("broker-b", "another-gold"),
            market_type="spot_otc", rights_status="research_approved",
            rights_evidence_ref="approved-data-contract",
        )


def test_new_stream_reconstructs_archive_after_writer_process_crashes(tmp_path):
    database = tmp_path / "restart-recovery.sqlite"
    payload = make_payload(T0)
    script = """
import os, sys
from datetime import datetime
from app.data.raw_event_store import RawEventStore
payload = bytes.fromhex(sys.argv[2])
decoded = __import__("json").loads(payload)
store = RawEventStore(sys.argv[1])
store.append(
    provider="broker-a", feed_id="spot-gold", instrument="XAUUSD",
    market_type="spot_otc",
    source_timestamp=datetime.fromisoformat(decoded["source_timestamp"]),
    received_at=datetime.fromisoformat(decoded["received_at"]),
    payload=payload, rights_status="research_approved",
    rights_evidence_ref="approved-data-contract",
)
os._exit(25)
"""
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, "-c", script, str(database), payload.hex()], cwd=root
    )
    assert result.returncode == 25

    archive = RawEventStore(database)
    restarted = ContinuousXAUUSDStream(archive=archive)
    restarted.register_feed(
        provider="broker-a", feed_id="spot-gold",
        normalizer=JsonNormalizer("broker-a", "spot-gold"),
        market_type="spot_otc", rights_status="research_approved",
        rights_evidence_ref="approved-data-contract",
    )
    reports = restarted.recover(batch_size=1)
    assert reports[("broker-a", "spot-gold")].restored_quotes == 1
    snapshot = restarted.snapshot(
        "broker-a", "spot-gold", T0.replace(microsecond=0),
        created_at=T0.replace(microsecond=0) + timedelta(seconds=1),
    )
    assert snapshot.event_count == 1
