from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.data.one_second_aggregator import OneSecondAggregator
from app.data.quote_contract import NormalizedQuote
from app.data.raw_event_store import RawEventStore
from app.data.replay_checkpoints import ReplayCheckpointStore
from app.data.replay_service import RawEventReplayService

UTC = timezone.utc
START = datetime(2026, 2, 1, 12, 0, 0, tzinfo=UTC)


class JsonNormalizer:
    def normalize(self, payload):
        return NormalizedQuote(
            provider=payload["provider"],
            feed_id=payload["feed_id"],
            instrument=payload["instrument"],
            source_timestamp=datetime.fromisoformat(payload["source_timestamp"]),
            received_at=datetime.fromisoformat(payload["received_at"]),
            bid=Decimal(payload["bid"]),
            ask=Decimal(payload["ask"]),
            sequence_id=payload.get("sequence_id"),
        )


def add_event(store, index, *, received_at=None, raw=None):
    received = received_at or START + timedelta(microseconds=index)
    payload = raw or (
        '{"provider":"p1","feed_id":"gold","instrument":"XAUUSD",'
        f'"source_timestamp":"{received.isoformat()}",'
        f'"received_at":"{received.isoformat()}",'
        '"bid":"2000.10","ask":"2000.20",'
        f'"sequence_id":"s-{index}"' + "}"
    ).encode()
    return store.append(
        provider="p1",
        feed_id="gold",
        instrument="XAUUSD",
        market_type="spot_otc",
        received_at=received,
        source_timestamp=received,
        payload=payload,
        rights_status="research_approved",
        rights_evidence_ref="rights-001",
    )


def service(store, checkpoints, aggregator, *, batch_size=2):
    return RawEventReplayService(
        archive=store,
        checkpoints=checkpoints,
        normalizer=JsonNormalizer(),
        aggregator=aggregator,
        consumer_id="market-state-v1",
        provider="p1",
        feed_id="gold",
        batch_size=batch_size,
    )


def test_replay_checkpoint_isolated_and_cannot_move_backwards(tmp_path):
    checkpoints = ReplayCheckpointStore(tmp_path / "checkpoints.db")
    assert checkpoints.get("consumer-a", "p1", "gold") is None
    first = checkpoints.save(
        "consumer-a", "p1", "gold", received_at=START, event_id=10
    )
    assert checkpoints.get("consumer-a", "p1", "gold") == first
    assert checkpoints.get("consumer-b", "p1", "gold") is None
    # A later append may legitimately carry an older provider timestamp.
    later = checkpoints.save(
        "consumer-a", "p1", "gold",
        received_at=START - timedelta(microseconds=1), event_id=11,
    )
    assert later.event_id == 11
    with pytest.raises(ValueError, match="cannot move backwards"):
        checkpoints.save(
            "consumer-a", "p1", "gold",
            received_at=START + timedelta(days=1), event_id=9,
        )


def test_replay_resumes_within_process_and_rebuilds_after_restart(tmp_path):
    archive = RawEventStore(tmp_path / "raw.db")
    checkpoints = ReplayCheckpointStore(tmp_path / "checkpoints.db")
    ids = [add_event(archive, i) for i in range(3)]
    aggregator = OneSecondAggregator()
    worker = service(archive, checkpoints, aggregator)

    first = worker.run(max_events=2)
    assert first.processed == 2
    assert first.checkpoint.event_id == ids[1]
    second = worker.run()
    assert second.processed == 1
    assert second.checkpoint.event_id == ids[2]

    snap = aggregator.snapshot(
        "p1", "gold", START.replace(microsecond=0),
        created_at=START.replace(microsecond=0) + timedelta(seconds=1),
    )
    assert snap.event_count == 3

    # A new worker has a fresh in-memory aggregator. It must replay the full
    # archive to reconstruct that state, despite the durable progress marker.
    restarted_aggregator = OneSecondAggregator()
    restarted = service(archive, checkpoints, restarted_aggregator)
    rebuilt = restarted.run()
    assert rebuilt.processed == 3
    assert rebuilt.checkpoint.event_id == ids[2]
    rebuilt_snap = restarted_aggregator.snapshot(
        "p1", "gold", START.replace(microsecond=0),
        created_at=START.replace(microsecond=0) + timedelta(seconds=1),
    )
    assert rebuilt_snap.event_count == 3
    assert restarted.run().processed == 0


def test_replay_failure_does_not_advance_checkpoint(tmp_path):
    archive = RawEventStore(tmp_path / "raw.db")
    checkpoints = ReplayCheckpointStore(tmp_path / "checkpoints.db")
    add_event(archive, 1, raw=b"{malformed")
    worker = service(archive, checkpoints, OneSecondAggregator())

    with pytest.raises(ValueError, match="not valid JSON"):
        worker.run()
    assert checkpoints.get("market-state-v1", "p1", "gold") is None


def test_replay_cursor_uses_append_id_for_same_receive_timestamp(tmp_path):
    archive = RawEventStore(tmp_path / "raw.db")
    first = add_event(archive, 1, received_at=START)
    second = add_event(archive, 2, received_at=START)
    third = add_event(archive, 3, received_at=START + timedelta(microseconds=1))

    remaining = list(archive.iter_events_after_id(
        "p1", "gold", event_id=first, batch_size=1
    ))
    assert [event.event_id for event in remaining] == [second, third]


def test_raw_store_uses_fixed_microsecond_timestamp_encoding(tmp_path):
    archive = RawEventStore(tmp_path / "raw.db")
    first = add_event(archive, 1, received_at=START)
    second = add_event(archive, 2, received_at=START + timedelta(microseconds=1))
    events = list(archive.iter_events("p1", "gold"))
    assert [event.event_id for event in events] == [first, second]
    assert events[0].received_at < events[1].received_at


@pytest.mark.parametrize("max_events", [-1, True, 1.5])
def test_replay_rejects_invalid_max_events(tmp_path, max_events):
    archive = RawEventStore(tmp_path / "raw.db")
    worker = service(
        archive, ReplayCheckpointStore(tmp_path / "checkpoints.db"),
        OneSecondAggregator(),
    )
    with pytest.raises(ValueError, match="non-negative integer"):
        worker.run(max_events=max_events)



def test_replay_preserves_append_order_when_receive_time_moves_backwards(tmp_path):
    archive = RawEventStore(tmp_path / "out-of-order.db")
    checkpoints = ReplayCheckpointStore(tmp_path / "checkpoints.db")
    later_time = START + timedelta(seconds=2)
    earlier_time = START + timedelta(seconds=1)
    first_id = add_event(archive, 1, received_at=later_time)
    second_id = add_event(archive, 2, received_at=earlier_time)

    stored = list(archive.iter_events_after_id("p1", "gold", event_id=0, batch_size=1))
    assert [event.event_id for event in stored] == [first_id, second_id]

    aggregator = OneSecondAggregator()
    worker = service(archive, checkpoints, aggregator, batch_size=1)
    report = worker.run()
    assert report.processed == 2
    assert report.checkpoint.event_id == second_id
    assert report.checkpoint.received_at == earlier_time

    snapshot = aggregator.snapshot(
        "p1", "gold", START.replace(microsecond=0) + timedelta(seconds=1),
        created_at=START.replace(microsecond=0) + timedelta(seconds=3),
    )
    assert snapshot.event_count == 2
    assert "out_of_order_receive_timestamp" in snapshot.flags
