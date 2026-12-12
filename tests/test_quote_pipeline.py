from datetime import datetime, timedelta, timezone

import pytest

from app.data.feed_health import FeedHealthMonitor, FeedHealthStatus
from app.data.quote_contract import NormalizedQuote
from app.data.raw_event_store import RawEventStore
from app.intelligence.quote_pipeline import QuoteIntelligencePipeline


UTC = timezone.utc


def make_quote(i, *, delay_ms=100, provider="demo", feed="gold"):
    source_time = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(seconds=i)
    return NormalizedQuote(
        provider=provider,
        feed_id=feed,
        instrument="XAUUSD",
        source_timestamp=source_time,
        received_at=source_time + timedelta(milliseconds=delay_ms),
        bid=str(2000 + i * 0.2),
        ask=str(2000 + i * 0.2 + 0.1),
    )


def make_pipeline(tmp_path):
    store = RawEventStore(tmp_path / "raw.sqlite3")
    return QuoteIntelligencePipeline(
        provider="demo",
        feed_id="gold",
        market_type="spot_otc",
        raw_store=store,
        rights_status="research_approved",
        rights_evidence_ref="test-fixture-rights",
        health_monitor=FeedHealthMonitor(source_clock_offset=timedelta(0)),
    )


def test_pipeline_archives_original_bytes_and_emits_paper_decisions(tmp_path):
    pipeline = make_pipeline(tmp_path)
    result = None
    for i in range(62):
        raw = ('{"event":' + str(i) + '}').encode()
        result = pipeline.ingest(make_quote(i), raw_payload=raw)

    assert result is not None
    assert result.health.status is FeedHealthStatus.HEALTHY
    assert result.decision.action == "BUY"
    assert result.decision.paper_only is True
    archived = list(pipeline.raw_store.iter_events("demo", "gold"))
    assert len(archived) == 62
    assert archived[-1].payload == b'{"event":61}'


def test_degraded_delivery_latency_vetoes_directional_decision(tmp_path):
    pipeline = make_pipeline(tmp_path)
    result = None
    for i in range(62):
        result = pipeline.ingest(
            make_quote(i, delay_ms=1500 if i == 61 else 100),
            raw_payload=f"event-{i}".encode(),
        )

    assert result is not None
    assert result.health.status is FeedHealthStatus.DEGRADED
    assert result.decision.action == "NO_TRADE"
    assert result.decision.score == 0.0
    assert "Feed-health veto" in result.decision.reason


def test_pipeline_rejects_wrong_feed_before_archiving(tmp_path):
    pipeline = make_pipeline(tmp_path)
    with pytest.raises(ValueError, match="identity"):
        pipeline.ingest(
            make_quote(0, provider="other"),
            raw_payload=b"original",
        )
    assert list(pipeline.raw_store.iter_events("demo", "gold")) == []


def test_pipeline_requires_receive_timestamp(tmp_path):
    pipeline = make_pipeline(tmp_path)
    quote = make_quote(0)
    quote = NormalizedQuote(
        provider="demo", feed_id="gold", instrument="XAUUSD",
        source_timestamp=quote.source_timestamp, bid="2000", ask="2000.1",
    )
    with pytest.raises(ValueError, match="received_at"):
        pipeline.ingest(quote, raw_payload=b"original")


def test_unaligned_source_clock_vetoes_directional_decision(tmp_path):
    store = RawEventStore(tmp_path / "raw-untrusted-clock.sqlite3")
    pipeline = QuoteIntelligencePipeline(
        provider="demo",
        feed_id="gold",
        market_type="spot_otc",
        raw_store=store,
        rights_status="research_approved",
        rights_evidence_ref="test-fixture-rights",
    )
    result = None
    for i in range(62):
        quote = make_quote(i)
        quote = NormalizedQuote(
            provider=quote.provider, feed_id=quote.feed_id, instrument=quote.instrument,
            source_timestamp=quote.source_timestamp + timedelta(milliseconds=650),
            received_at=quote.received_at, bid=quote.bid, ask=quote.ask,
        )
        result = pipeline.ingest(quote, raw_payload=f"event-{i}".encode())
    assert result is not None
    assert result.health.source_clock_aligned is False
    assert result.health.last_delivery_latency is None
    assert result.decision.action == "NO_TRADE"
    assert "source clock is not aligned" in result.decision.reason
