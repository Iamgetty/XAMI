from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.data.tickfeed_checkpoint import TickFeedCheckpointStore
from app.data.tickfeed_collector import TickFeedIncrementalCollector, TickFeedRateBudgetExceeded
from app.data.tickfeed_adapter import TickFeedTickPage
from app.data.approved_source_registry import ProviderEvent
from app.intelligence.cross_market import GoldMarketObservation

UTC = timezone.utc
T0 = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


def event(ms, bid):
    stamp = T0 + timedelta(milliseconds=ms)
    observation = GoldMarketObservation(
        provider="TickFeed", feed_id="tickfeed-rest-ticks", instrument="XAUUSD",
        market_type="spot_otc", contract_month=None, source_timestamp=stamp,
        received_at=stamp + timedelta(milliseconds=10),
        bid=Decimal(str(bid)), ask=Decimal(str(bid + 0.1)),
        currency="USD", quote_unit="USD/troy_ounce",
        rights_status="research_approved", rights_evidence_ref="approved-evidence",
    )
    return ProviderEvent(observation, b'{"raw":"page"}', "application/json")


class FakeAdapter:
    provider = "TickFeed"
    feed_id = "tickfeed-rest-ticks"
    instrument = "XAUUSD"

    def __init__(self, events):
        self.events = events

    def fetch_tick_page(self, *, since, end, limit):
        selected = tuple(
            item for item in self.events
            if since <= item.observation.source_timestamp <= end
        )
        return TickFeedTickPage(selected, False, None, len(selected))

    @staticmethod
    def _parse_time(value, field):
        return datetime.fromisoformat(value.replace("Z", "+00:00"))


def test_checkpoint_survives_restart_and_suppresses_overlap(tmp_path):
    checkpoint = TickFeedCheckpointStore(tmp_path / "collector.sqlite")
    old = event(850, 4200.1)
    adapter = FakeAdapter([old])
    first = TickFeedIncrementalCollector(
        adapter, start_time=T0, overlap=timedelta(milliseconds=100),
        checkpoint_store=checkpoint, clock=lambda: T0 + timedelta(seconds=1),
    )
    result = first.poll_once(end_time=T0 + timedelta(seconds=1))
    assert result.events == (old,)
    assert first.cursor == T0 + timedelta(milliseconds=900)
    first.acknowledge_archived(result)

    new = event(1200, 4200.2)
    restarted = TickFeedIncrementalCollector(
        FakeAdapter([old, new]), start_time=T0, overlap=timedelta(milliseconds=100),
        checkpoint_store=checkpoint, clock=lambda: T0 + timedelta(seconds=2),
    )
    assert restarted.cursor == T0 + timedelta(milliseconds=900)
    resumed = restarted.poll_once(end_time=T0 + timedelta(seconds=2))
    assert resumed.events == (new,)
    assert resumed.duplicate_overlap_count == 1


def test_checkpoint_does_not_advance_before_archive_acknowledgement(tmp_path):
    checkpoint = TickFeedCheckpointStore(tmp_path / "collector.sqlite")
    tick = event(850, 4200.1)
    collector = TickFeedIncrementalCollector(
        FakeAdapter([tick]), start_time=T0, overlap=timedelta(milliseconds=100),
        checkpoint_store=checkpoint, clock=lambda: T0 + timedelta(seconds=1),
    )
    pending = collector.poll_once(end_time=T0 + timedelta(seconds=1))
    assert collector.pending_result is pending
    try:
        collector.poll_once(end_time=T0 + timedelta(seconds=2))
    except RuntimeError as exc:
        assert "acknowledge" in str(exc)
    else:
        raise AssertionError("collector must require acknowledgement before next poll")

    restarted = TickFeedIncrementalCollector(
        FakeAdapter([tick]), start_time=T0, overlap=timedelta(milliseconds=100),
        checkpoint_store=checkpoint, clock=lambda: T0 + timedelta(seconds=2),
    )
    assert restarted.cursor == T0
    replay = restarted.poll_once(end_time=T0 + timedelta(seconds=1))
    assert replay.events == (tick,)



def test_rolling_request_budget_survives_process_restart(tmp_path):
    checkpoint = TickFeedCheckpointStore(tmp_path / "collector.sqlite")
    collector = TickFeedIncrementalCollector(
        FakeAdapter([]), start_time=T0, overlap=timedelta(milliseconds=100),
        max_requests_per_minute=1, checkpoint_store=checkpoint,
        clock=lambda: T0 + timedelta(seconds=1),
    )
    result = collector.poll_once(end_time=T0 + timedelta(seconds=1))
    collector.acknowledge_archived(result)

    restarted = TickFeedIncrementalCollector(
        FakeAdapter([]), start_time=T0, overlap=timedelta(milliseconds=100),
        max_requests_per_minute=1, checkpoint_store=checkpoint,
        clock=lambda: T0 + timedelta(seconds=2),
    )
    try:
        restarted.poll_once(end_time=T0 + timedelta(seconds=2))
    except TickFeedRateBudgetExceeded:
        pass
    else:
        raise AssertionError("restart must not reset TickFeed request budget")
