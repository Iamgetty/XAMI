import json
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from app.data.bounded_quote_processor import BoundedQuoteProcessor, EventQueueFull
from app.data.event_ingestion import RawFirstQuoteIngestor
from app.data.one_second_aggregator import OneSecondAggregator
from app.data.quote_contract import NormalizedQuote
from app.data.raw_event_store import RawEventStore

UTC = timezone.utc
RECEIVED = datetime(2026, 1, 1, 12, 0, 0, 123456, tzinfo=UTC)


class JsonQuoteNormalizer:
    def __init__(self, *, provider="provider-a", feed_id="gold-stream"):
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


def build(tmp_path, normalizer=None, processor=None):
    archive = RawEventStore(tmp_path / "events.sqlite")
    aggregator = OneSecondAggregator()
    ingestor = RawFirstQuoteIngestor(
        archive=archive,
        normalizer=normalizer or JsonQuoteNormalizer(),
        aggregator=aggregator,
        provider="provider-a",
        feed_id="gold-stream",
        market_type="spot_otc",
        rights_status="research_approved",
        rights_evidence_ref="approved-contract-001",
        processor=processor,
    )
    return archive, aggregator, ingestor


def payload(received=RECEIVED):
    return json.dumps({
        "instrument": "XAUUSD",
        "source_timestamp": received.isoformat(),
        "received_at": received.isoformat(),
        "bid": "2000.10",
        "ask": "2000.20",
        "sequence_id": "seq-001",
    }, separators=(",", ":")).encode()


def test_raw_bytes_are_archived_before_normalization_and_then_aggregated(tmp_path):
    archive, aggregator, ingestor = build(tmp_path)
    raw = payload()
    result = ingestor.ingest(raw, received_at=RECEIVED)

    stored = list(archive.iter_events("provider-a", "gold-stream"))
    assert len(stored) == 1
    assert stored[0].payload == raw
    assert stored[0].source_timestamp is None
    assert result.raw_event_id == stored[0].event_id
    assert result.quote.bid == Decimal("2000.10")
    snap = aggregator.snapshot(
        "provider-a", "gold-stream",
        datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC),
        created_at=datetime(2026, 1, 1, 12, 0, 1, tzinfo=UTC),
    )
    assert snap.event_count == 1


def test_malformed_json_is_archived_before_parse_error(tmp_path):
    archive, _, ingestor = build(tmp_path)
    raw = b'{"broken":'
    with pytest.raises(ValueError, match="raw event archived"):
        ingestor.ingest(raw, received_at=RECEIVED)
    stored = list(archive.iter_events("provider-a", "gold-stream"))
    assert len(stored) == 1
    assert stored[0].payload == raw


def test_invalid_normalization_does_not_erase_archived_raw_event(tmp_path):
    archive, _, ingestor = build(tmp_path)
    raw = payload().replace(b'"instrument":"XAUUSD"', b'"instrument":"GC"')
    with pytest.raises(ValueError, match="exactly XAUUSD"):
        ingestor.ingest(raw, received_at=RECEIVED)
    assert len(list(archive.iter_events("provider-a", "gold-stream"))) == 1


def test_transport_identity_cannot_be_overridden_by_payload_adapter(tmp_path):
    archive, aggregator, ingestor = build(
        tmp_path, JsonQuoteNormalizer(provider="other-provider")
    )
    with pytest.raises(ValueError, match="identity differs"):
        ingestor.ingest(payload(), received_at=RECEIVED)
    assert len(list(archive.iter_events("provider-a", "gold-stream"))) == 1
    assert aggregator.snapshot(
        "provider-a", "gold-stream",
        datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC),
        created_at=datetime(2026, 1, 1, 12, 0, 1, tzinfo=UTC),
    ).event_count == 0


def test_receive_time_must_match_transport_boundary(tmp_path):
    archive, _, ingestor = build(tmp_path)
    later = RECEIVED.replace(microsecond=123457)
    with pytest.raises(ValueError, match="receive time differs"):
        ingestor.ingest(payload(later), received_at=RECEIVED)
    assert len(list(archive.iter_events("provider-a", "gold-stream"))) == 1



def test_full_bounded_queue_keeps_raw_event_archived_for_replay(tmp_path):
    archive = RawEventStore(tmp_path / "events.sqlite")
    aggregator = OneSecondAggregator()
    processor = BoundedQuoteProcessor(aggregator, capacity=1)
    ingestor = RawFirstQuoteIngestor(
        archive=archive,
        normalizer=JsonQuoteNormalizer(),
        aggregator=aggregator,
        provider="provider-a",
        feed_id="gold-stream",
        market_type="spot_otc",
        rights_status="research_approved",
        rights_evidence_ref="approved-contract-001",
        processor=processor,
    )

    ingestor.ingest(payload(), received_at=RECEIVED)
    later = RECEIVED.replace(microsecond=123457)
    with pytest.raises(EventQueueFull, match="remains in raw archive"):
        ingestor.ingest(payload(later), received_at=later)

    stored = list(archive.iter_events("provider-a", "gold-stream"))
    assert len(stored) == 2
    assert [event.payload for event in stored] == [payload(), payload(later)]
    assert processor.stats().pending == 1
    assert processor.stats().rejected_full == 1
    assert processor.drain() == 1
