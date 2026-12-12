from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.data.tickfeed_collector import TickFeedIncrementalCollector, TickFeedRateBudgetExceeded
from app.data.tickfeed_adapter import TickFeedTickPage
from app.intelligence.cross_market import GoldMarketObservation
from app.data.approved_source_registry import ProviderEvent

UTC = timezone.utc
T0 = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


def event(ms, bid, ask):
    stamp = T0 + timedelta(milliseconds=ms)
    obs = GoldMarketObservation(
        provider="TickFeed", feed_id="tickfeed-rest-ticks", instrument="XAUUSD",
        market_type="spot_otc", contract_month=None, source_timestamp=stamp,
        received_at=T0 + timedelta(seconds=1), bid=Decimal(str(bid)), ask=Decimal(str(ask)),
        currency="USD", quote_unit="USD/troy_ounce", rights_status="research_approved",
        rights_evidence_ref="supplier-approval",
    )
    return ProviderEvent(obs, b'{"tick":1}', "application/json")


class FakeAdapter:
    def __init__(self, pages):
        self.pages = list(pages)
        self.calls = []

    def fetch_tick_page(self, *, since, end, limit):
        self.calls.append((since, end, limit))
        return self.pages.pop(0)

    @staticmethod
    def _parse_time(value, field):
        return datetime.fromisoformat(value.replace("Z", "+00:00"))


def make_page(events, truncated=False, next_start_time=None):
    return TickFeedTickPage(tuple(events), truncated, next_start_time, len(events))


def test_collector_follows_pagination_and_preserves_same_millisecond_distinct_ticks():
    adapter = FakeAdapter([
        make_page([event(100, 4200.1, 4200.2)], True, "2026-12-11T12:00:00.100Z"),
        make_page([event(100, 4200.11, 4200.21), event(200, 4200.2, 4200.3)]),
    ])
    collector = TickFeedIncrementalCollector(adapter, start_time=T0, clock=lambda: T0 + timedelta(seconds=1))
    result = collector.poll_once(end_time=T0 + timedelta(seconds=2))
    assert result.fetched_count == 3
    assert len(result.events) == 3
    assert result.request_count == 2
    assert adapter.calls[1][0] == T0 + timedelta(milliseconds=100)


def test_collector_deduplicates_replayed_overlap_by_multiplicity_not_timestamp():
    first = [event(100, 4200.1, 4200.2), event(100, 4200.11, 4200.21)]
    adapter = FakeAdapter([
        make_page(first),
        make_page(first + [event(150, 4200.12, 4200.22)]),
        make_page(first + [event(150, 4200.12, 4200.22)]),
    ])
    collector = TickFeedIncrementalCollector(adapter, start_time=T0, clock=lambda: T0 + timedelta(seconds=1))
    one = collector.poll_once(end_time=T0 + timedelta(seconds=1))
    two = collector.poll_once(end_time=T0 + timedelta(seconds=2))
    three = collector.poll_once(end_time=T0 + timedelta(seconds=3))
    assert len(one.events) == 2
    assert len(two.events) == 1
    assert two.events[0].observation.source_timestamp == T0 + timedelta(milliseconds=150)
    assert len(three.events) == 0


def test_collector_advances_cursor_across_quiet_period_and_enforces_budget():
    adapter = FakeAdapter([make_page([]), make_page([])])
    collector = TickFeedIncrementalCollector(
        adapter, start_time=T0, max_requests_per_minute=1,
        clock=lambda: T0 + timedelta(seconds=1),
    )
    collector.poll_once(end_time=T0 + timedelta(seconds=2))
    try:
        collector.poll_once(end_time=T0 + timedelta(seconds=3))
    except TickFeedRateBudgetExceeded:
        pass
    else:
        raise AssertionError("request budget should fail closed")



def test_collector_rejects_provider_events_outside_requested_page_window():
    import pytest

    adapter = FakeAdapter([make_page([event(2500, 4200.1, 4200.2)])])
    collector = TickFeedIncrementalCollector(
        adapter, start_time=T0, clock=lambda: T0 + timedelta(seconds=1),
    )
    with pytest.raises(RuntimeError, match="outside the requested page window"):
        collector.poll_once(end_time=T0 + timedelta(seconds=2))


def test_collector_rejects_pagination_cursor_beyond_requested_window():
    import pytest

    adapter = FakeAdapter([
        make_page([event(100, 4200.1, 4200.2)], True, "2026-12-11T12:00:03Z"),
    ])
    collector = TickFeedIncrementalCollector(
        adapter, start_time=T0, clock=lambda: T0 + timedelta(seconds=1),
    )
    with pytest.raises(RuntimeError, match="advanced beyond the requested window"):
        collector.poll_once(end_time=T0 + timedelta(seconds=2))
