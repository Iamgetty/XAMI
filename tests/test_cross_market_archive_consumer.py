from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from app.data.cross_market_archive_consumer import (
    CheckpointConflict, CrossMarketArchiveConsumer, CrossMarketConsumerCheckpointStore, ConsumerBatch,
)
from app.data.cross_market_event_store import CrossMarketEventStore
from app.intelligence.cross_market import GoldMarketObservation

UTC = timezone.utc
T0 = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


def add(store, second, *, provider="vendor-a", feed="gold"):
    at = T0 + timedelta(seconds=second)
    observation = GoldMarketObservation(
        provider=provider, feed_id=feed, instrument="XAUUSD", market_type="broker_cfd",
        source_timestamp=at, received_at=at + timedelta(milliseconds=20),
        bid=str(2000 + second), ask=str(2000.1 + second), currency="USD", quote_unit="USD/oz",
        rights_status="research_approved", rights_evidence_ref="approved-grant",
    )
    return store.append(observation, payload=f"event-{provider}-{feed}-{second}".encode())


def setup(tmp_path):
    archive = CrossMarketEventStore(tmp_path / "events.sqlite")
    checkpoints = CrossMarketConsumerCheckpointStore(tmp_path / "consumer-cursors.sqlite")
    return archive, checkpoints, CrossMarketArchiveConsumer(archive, checkpoints)


def test_cursor_advances_only_after_acknowledgement_and_resumes_after_restart(tmp_path):
    archive, checkpoints, consumer = setup(tmp_path)
    first = add(archive, 1)
    second = add(archive, 2)
    batch = consumer.read_batch("feature-builder", "vendor-a", "gold", limit=1)
    assert [event.event_id for event in batch.events] == [first]
    assert checkpoints.load("feature-builder", "vendor-a", "gold") == 0
    assert consumer.acknowledge(batch, committed_at=T0 + timedelta(seconds=3)) == first
    assert checkpoints.load("feature-builder", "vendor-a", "gold") == first
    restarted = CrossMarketArchiveConsumer(
        archive, CrossMarketConsumerCheckpointStore(tmp_path / "consumer-cursors.sqlite")
    )
    next_batch = restarted.read_batch("feature-builder", "vendor-a", "gold")
    assert [event.event_id for event in next_batch.events] == [second]


def test_unacknowledged_batch_is_replayed_after_restart(tmp_path):
    archive, _, consumer = setup(tmp_path)
    ids = (add(archive, 1), add(archive, 2))
    first = consumer.read_batch("research", "vendor-a", "gold")
    assert tuple(event.event_id for event in first.events) == ids
    restarted = CrossMarketArchiveConsumer(
        archive, CrossMarketConsumerCheckpointStore(tmp_path / "consumer-cursors.sqlite")
    )
    again = restarted.read_batch("research", "vendor-a", "gold")
    assert tuple(event.event_id for event in again.events) == ids


def test_consumer_cursors_are_isolated_by_consumer_and_feed(tmp_path):
    archive, checkpoints, consumer = setup(tmp_path)
    a = add(archive, 1, provider="vendor-a", feed="gold")
    b = add(archive, 1, provider="vendor-b", feed="spot")
    batch_a = consumer.read_batch("consumer-one", "vendor-a", "gold")
    consumer.acknowledge(batch_a, committed_at=T0 + timedelta(seconds=2))
    assert checkpoints.load("consumer-one", "vendor-a", "gold") == a
    assert checkpoints.load("consumer-two", "vendor-a", "gold") == 0
    assert checkpoints.load("consumer-one", "vendor-b", "spot") == 0
    batch_b = consumer.read_batch("consumer-one", "vendor-b", "spot")
    assert [event.event_id for event in batch_b.events] == [b]


def test_bounded_batches_advance_by_last_feed_event_id_only(tmp_path):
    archive, checkpoints, consumer = setup(tmp_path)
    ids = tuple(add(archive, i) for i in range(1, 5))
    batch = consumer.read_batch("consumer", "vendor-a", "gold", limit=2)
    assert tuple(event.event_id for event in batch.events) == ids[:2]
    consumer.acknowledge(batch, committed_at=T0 + timedelta(seconds=5))
    assert checkpoints.load("consumer", "vendor-a", "gold") == ids[1]
    rest = consumer.read_batch("consumer", "vendor-a", "gold", limit=2)
    assert tuple(event.event_id for event in rest.events) == ids[2:]


def test_concurrent_stale_batch_cannot_overwrite_advanced_cursor(tmp_path):
    archive, _, consumer = setup(tmp_path)
    add(archive, 1)
    add(archive, 2)
    first_worker = consumer.read_batch("shared", "vendor-a", "gold", limit=1)
    second_worker = consumer.read_batch("shared", "vendor-a", "gold", limit=2)
    consumer.acknowledge(first_worker, committed_at=T0 + timedelta(seconds=3))
    with pytest.raises(CheckpointConflict, match="checkpoint changed"):
        consumer.acknowledge(second_worker, committed_at=T0 + timedelta(seconds=4))


def test_acknowledgement_rejects_forged_or_skipped_archive_events(tmp_path):
    archive, _, consumer = setup(tmp_path)
    first = add(archive, 1)
    second = add(archive, 2)
    batch = consumer.read_batch("consumer", "vendor-a", "gold", limit=1)
    forged = replace(batch, events=(replace(batch.events[0], event_id=second),))
    with pytest.raises(ValueError, match="does not match"):
        consumer.acknowledge(forged, committed_at=T0 + timedelta(seconds=3))
    assert consumer.acknowledge(batch, committed_at=T0 + timedelta(seconds=3)) == first


def test_empty_batch_cannot_be_acknowledged_and_invalid_limits_fail(tmp_path):
    _, _, consumer = setup(tmp_path)
    empty = consumer.read_batch("consumer", "vendor-a", "gold")
    with pytest.raises(ValueError, match="empty batch"):
        consumer.acknowledge(empty, committed_at=T0)
    with pytest.raises(ValueError, match="positive integer"):
        consumer.read_batch("consumer", "vendor-a", "gold", limit=0)


def test_checkpoint_history_is_durable_and_append_only(tmp_path):
    archive, checkpoints, consumer = setup(tmp_path)
    event_id = add(archive, 1)
    batch = consumer.read_batch("consumer", "vendor-a", "gold")
    consumer.acknowledge(batch, committed_at=T0 + timedelta(seconds=2))
    history = checkpoints.history("consumer", "vendor-a", "gold")
    assert history[0][0:2] == (0, event_id)
    import sqlite3
    with sqlite3.connect(checkpoints.path) as db:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute("DELETE FROM cross_market_consumer_checkpoint_history")