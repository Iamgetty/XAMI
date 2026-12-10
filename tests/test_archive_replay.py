import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.data.archive_replay import replay_feed
from app.data.one_second_aggregator import OneSecondAggregator
from app.data.quote_contract import NormalizedQuote
from app.data.raw_event_store import RawEventStore

UTC = timezone.utc


class JsonNormalizer:
    def __init__(self, provider="broker-a", feed_id="gold"):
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


def raw_payload(received, bid="2000.10"):
    return json.dumps({
        "instrument": "XAUUSD",
        "source_timestamp": received.isoformat(),
        "received_at": received.isoformat(),
        "bid": bid,
        "ask": "2000.20",
    }, separators=(",", ":")).encode()


def append(archive, received, payload=None):
    return archive.append(
        provider="broker-a", feed_id="gold", instrument="XAUUSD",
        market_type="spot_otc", received_at=received,
        payload=payload or raw_payload(received),
        rights_status="research_approved", rights_evidence_ref="rights-001",
    )


def test_replay_rebuilds_quotes_from_raw_archive_in_append_order(tmp_path):
    archive = RawEventStore(tmp_path / "raw.sqlite")
    first = datetime(2026, 1, 1, tzinfo=UTC)
    later = first + timedelta(milliseconds=2)
    out_of_order = first + timedelta(milliseconds=1)
    append(archive, first)
    append(archive, later)
    append(archive, out_of_order)

    aggregator = OneSecondAggregator()
    report = replay_feed(
        archive, provider="broker-a", feed_id="gold",
        normalizer=JsonNormalizer(), aggregator=aggregator, batch_size=1,
    )

    assert report.archived_events == 3
    assert report.restored_quotes == 3
    assert report.rejected_events == 0
    assert report.last_event_id == 3
    snapshot = aggregator.snapshot(
        "broker-a", "gold", first,
        created_at=first + timedelta(seconds=1),
    )
    assert snapshot.event_count == 3
    assert "out_of_order_receive_timestamp" in snapshot.flags


def test_replay_keeps_malformed_raw_event_and_reports_it(tmp_path):
    archive = RawEventStore(tmp_path / "raw.sqlite")
    stamp = datetime(2026, 1, 1, tzinfo=UTC)
    append(archive, stamp, b'{"broken":')
    append(archive, stamp + timedelta(milliseconds=1))

    report = replay_feed(
        archive, provider="broker-a", feed_id="gold",
        normalizer=JsonNormalizer(), aggregator=OneSecondAggregator(),
    )
    assert report.archived_events == 2
    assert report.restored_quotes == 1
    assert report.rejected_event_ids == (1,)
    assert len(list(archive.iter_events("broker-a", "gold"))) == 2


def test_replay_rejects_tampered_payload_and_continues(tmp_path):
    import sqlite3

    path = tmp_path / "raw.sqlite"
    archive = RawEventStore(path)
    stamp = datetime(2026, 1, 1, tzinfo=UTC)
    append(archive, stamp)
    append(archive, stamp + timedelta(milliseconds=1))
    with sqlite3.connect(path) as db:
        # Simulate external file-level tampering, not a normal SQL caller.
        db.execute("DROP TRIGGER raw_events_no_update")
        db.execute("UPDATE raw_provider_events SET payload=? WHERE event_id=1", (b"tampered",))

    report = replay_feed(
        archive, provider="broker-a", feed_id="gold",
        normalizer=JsonNormalizer(), aggregator=OneSecondAggregator(),
    )
    assert report.rejected_event_ids == (1,)
    assert report.restored_quotes == 1


def test_replay_rejects_identity_mismatch(tmp_path):
    archive = RawEventStore(tmp_path / "raw.sqlite")
    stamp = datetime(2026, 1, 1, tzinfo=UTC)
    append(archive, stamp)
    report = replay_feed(
        archive, provider="broker-a", feed_id="gold",
        normalizer=JsonNormalizer(provider="other"),
        aggregator=OneSecondAggregator(),
    )
    assert report.rejected_event_ids == (1,)
    assert report.restored_quotes == 0
