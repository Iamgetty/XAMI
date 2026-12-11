from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.data.approved_source_registry import (
    ApprovedSourceGrant, ApprovedSourceIngestionService, ProviderEvent,
)
from app.data.cross_market_event_store import CrossMarketEventStore
from app.data.tickfeed_adapter import TickFeedTickPage
from app.data.tickfeed_archive_pipeline import TickFeedArchivePipeline
from app.data.tickfeed_checkpoint import TickFeedCheckpointStore
from app.data.tickfeed_collector import TickFeedIncrementalCollector
from app.intelligence.cross_market import GoldMarketObservation

UTC = timezone.utc
T0 = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


def event(ms, bid):
    stamp = T0 + timedelta(milliseconds=ms)
    obs = GoldMarketObservation(
        provider="TickFeed", feed_id="tickfeed-rest-ticks", instrument="XAUUSD",
        market_type="spot_otc", contract_month=None, source_timestamp=stamp,
        received_at=T0 + timedelta(seconds=1), bid=Decimal(str(bid)),
        ask=Decimal(str(bid + 0.1)), currency="USD",
        quote_unit="USD/troy_ounce", rights_status="research_approved",
        rights_evidence_ref="tickfeed-written-approval",
    )
    return ProviderEvent(obs, b'{"ticks":[{"time":"sample"}]}', "application/json")


class FakeAdapter:
    provider = "TickFeed"
    feed_id = "tickfeed-rest-ticks"
    instrument = "XAUUSD"

    def __init__(self, events):
        self.events = events

    def fetch_tick_page(self, *, since, end, limit):
        selected = tuple(e for e in self.events if since <= e.observation.source_timestamp <= end)
        return TickFeedTickPage(selected, False, None, len(selected))


def make_services(path):
    grant = ApprovedSourceGrant(
        provider="TickFeed", feed_id="tickfeed-rest-ticks", market_type="spot_otc",
        instruments=frozenset({"XAUUSD"}), permitted_purposes=frozenset({"archive"}),
        rights_status="research_approved", evidence_ref="tickfeed-written-approval",
        approved_at=T0 - timedelta(days=1), expires_at=T0 + timedelta(days=30),
        retention_days=None,
    )
    from app.data.approved_source_registry import ApprovedSourceRegistry
    registry = ApprovedSourceRegistry([grant])
    store = CrossMarketEventStore(path)
    ingestion = ApprovedSourceIngestionService(registry, store)
    return store, ingestion


def test_pipeline_archives_through_rights_gate_then_acknowledges(tmp_path):
    path = tmp_path / "xami.sqlite"
    store, ingestion = make_services(path)
    checkpoint = TickFeedCheckpointStore(path)
    events = [event(100, 4200.1), event(200, 4200.2)]
    collector = TickFeedIncrementalCollector(
        FakeAdapter(events), start_time=T0, overlap=timedelta(milliseconds=50),
        checkpoint_store=checkpoint, clock=lambda: T0 + timedelta(seconds=2),
    )
    pipeline = TickFeedArchivePipeline(
        collector, ingestion, clock=lambda: T0 + timedelta(seconds=2),
    )
    result = pipeline.collect_and_archive_once(end_time=T0 + timedelta(seconds=2))
    assert len(result.archived_event_ids) == 2
    assert len(list(store.iter_events_after_id("TickFeed", "tickfeed-rest-ticks"))) == 2
    assert collector.pending_result is None
    restarted = TickFeedIncrementalCollector(
        FakeAdapter(events), start_time=T0, overlap=timedelta(milliseconds=50),
        checkpoint_store=checkpoint, clock=lambda: T0 + timedelta(seconds=3),
    )
    assert restarted.cursor == T0 + timedelta(milliseconds=1950)


def test_pipeline_prevalidates_entire_batch_before_writing(tmp_path):
    path = tmp_path / "xami-prevalidation.sqlite"
    store, ingestion = make_services(path)
    checkpoint = TickFeedCheckpointStore(path)
    valid = event(100, 4200.1)
    unauthorized = event(200, 4200.2)
    unauthorized = ProviderEvent(
        GoldMarketObservation(
            provider="TickFeed", feed_id="unregistered-feed", instrument="XAUUSD",
            market_type="spot_otc", source_timestamp=unauthorized.observation.source_timestamp,
            received_at=unauthorized.observation.received_at, bid=unauthorized.observation.bid,
            ask=unauthorized.observation.ask, currency="USD", quote_unit="USD/troy_ounce",
            rights_status="research_approved", rights_evidence_ref="tickfeed-written-approval",
        ),
        unauthorized.payload, unauthorized.content_type,
    )
    collector = TickFeedIncrementalCollector(
        FakeAdapter([valid, unauthorized]), start_time=T0,
        overlap=timedelta(milliseconds=50), checkpoint_store=checkpoint,
        clock=lambda: T0 + timedelta(seconds=2),
    )
    pipeline = TickFeedArchivePipeline(
        collector, ingestion, clock=lambda: T0 + timedelta(seconds=2),
    )
    import pytest
    from app.data.approved_source_registry import SourceApprovalError
    with pytest.raises(SourceApprovalError, match="no supplier grant"):
        pipeline.collect_and_archive_once(end_time=T0 + timedelta(seconds=2))
    assert list(store.iter_events_after_id("TickFeed", "tickfeed-rest-ticks")) == []
    assert collector.pending_result is not None


def test_pipeline_does_not_acknowledge_when_archive_fails_and_retries_pending(tmp_path):
    path = tmp_path / "xami.sqlite"
    store, ingestion = make_services(path)
    checkpoint = TickFeedCheckpointStore(path)
    events = [event(100, 4200.1), event(200, 4200.2)]
    collector = TickFeedIncrementalCollector(
        FakeAdapter(events), start_time=T0, overlap=timedelta(milliseconds=50),
        checkpoint_store=checkpoint, clock=lambda: T0 + timedelta(seconds=2),
    )

    class FailSecondArchive:
        def __init__(self):
            self.calls = 0

        def validate_archive(self, item, *, ingested_at):
            return ingestion.validate_archive(item, ingested_at=ingested_at)

        def archive(self, item, *, ingested_at):
            self.calls += 1
            if self.calls == 2:
                raise RuntimeError("simulated archive failure")
            return ingestion.archive(item, ingested_at=ingested_at)

    failing = TickFeedArchivePipeline(
        collector, FailSecondArchive(), clock=lambda: T0 + timedelta(seconds=2),
    )
    try:
        failing.collect_and_archive_once(end_time=T0 + timedelta(seconds=2))
    except RuntimeError as exc:
        assert "simulated" in str(exc)
    else:
        raise AssertionError("archive failure must propagate")
    assert collector.pending_result is not None

    retry = TickFeedArchivePipeline(
        collector, ingestion, clock=lambda: T0 + timedelta(seconds=3),
    )
    result = retry.collect_and_archive_once()
    assert len(result.archived_event_ids) == 2
    assert collector.pending_result is None
    # First insert was committed before the simulated failure; at-least-once
    # retry can duplicate it, which is documented rather than hidden.
    assert len(list(store.iter_events_after_id("TickFeed", "tickfeed-rest-ticks"))) == 3
