from datetime import datetime, timezone
from decimal import Decimal
from io import BytesIO
import json

import pytest

from app.data.tickfeed_adapter import TickFeedAPIError, TickFeedRESTAdapter

UTC = timezone.utc
RECEIVED = datetime(2026, 12, 11, 12, 1, tzinfo=UTC)


class FakeOpener:
    def __init__(self, payload):
        self.payload = payload
        self.request = None
        self.timeout = None

    def __call__(self, request, *, timeout):
        self.request = request
        self.timeout = timeout
        return BytesIO(json.dumps(self.payload, separators=(",", ":")).encode())


def adapter(payload):
    opener = FakeOpener(payload)
    source = TickFeedRESTAdapter(
        api_key="test-secret",
        rights_evidence_ref="supplier-approval-record",
        rights_status="research_approved",
        opener=opener,
        clock=lambda: RECEIVED,
    )
    return source, opener


def test_fetches_and_normalizes_tick_page_without_losing_same_millisecond_events():
    payload = {
        "symbol": "XAUUSD",
        "count": 2,
        "truncated": True,
        "next_start_time": "2026-12-11T12:00:00.125Z",
        "ticks": [
            {"time": "2026-12-11T12:00:00.125Z", "bid": 4200.1, "ask": 4200.2},
            {"time": "2026-12-11T12:00:00.125Z", "bid": 4200.11, "ask": 4200.21},
        ],
    }
    source, opener = adapter(payload)

    page = source.fetch_tick_page(
        since=datetime(2026, 12, 11, 12, 0, tzinfo=UTC),
        limit=100,
    )

    assert len(page.events) == 2
    assert page.truncated is True
    assert page.next_start_time == payload["next_start_time"]
    assert page.events[0].observation.source_timestamp == page.events[1].observation.source_timestamp
    assert page.events[0].observation.bid != page.events[1].observation.bid
    assert page.events[0].source_event_id is None
    assert page.events[0].observation.provider == "TickFeed"
    assert page.events[0].observation.market_type == "spot_otc"
    assert page.events[0].observation.received_at == RECEIVED
    assert page.events[0].payload == page.events[1].payload
    assert opener.request.get_header("X-api-key") == "test-secret"
    assert opener.request.get_header("User-agent").startswith("XAMI/")
    assert opener.timeout == 15.0


def test_fetch_events_returns_single_page_and_does_not_hide_pagination():
    payload = {
        "symbol": "XAUUSD",
        "count": 1,
        "truncated": True,
        "next_start_time": "2026-12-11T12:00:01.000Z",
        "ticks": [{"time": "2026-12-11T12:00:00.000Z", "bid": 4200, "ask": 4200.1}],
    }
    source, _ = adapter(payload)
    events = source.fetch_events(since=None, limit=1)
    assert len(events) == 1
    assert events[0].observation.instrument == "XAUUSD"


@pytest.mark.parametrize("payload", [
    {"symbol": "XAGUSD", "count": 0, "truncated": False, "ticks": []},
    {"symbol": "XAUUSD", "count": 1, "truncated": True, "ticks": []},
    {"symbol": "XAUUSD", "count": 2, "truncated": False, "ticks": [
        {"time": "2026-12-11T12:00:01Z", "bid": 4200, "ask": 4200.1},
    ]},
])
def test_rejects_malformed_or_wrong_instrument_responses(payload):
    source, _ = adapter(payload)
    with pytest.raises(TickFeedAPIError):
        source.fetch_tick_page()


def test_rejects_out_of_order_ticks():
    payload = {
        "symbol": "XAUUSD",
        "count": 2,
        "truncated": False,
        "ticks": [
            {"time": "2026-12-11T12:00:02Z", "bid": 4200, "ask": 4200.1},
            {"time": "2026-12-11T12:00:01Z", "bid": 4200, "ask": 4200.1},
        ],
    }
    source, _ = adapter(payload)
    with pytest.raises(TickFeedAPIError, match="chronological"):
        source.fetch_tick_page()


def test_requires_key_and_evidence_reference():
    with pytest.raises(ValueError, match="TICKFEED_API_KEY"):
        TickFeedRESTAdapter(api_key="", rights_evidence_ref="approval", rights_status="research_approved")
    with pytest.raises(ValueError, match="rights_evidence_ref"):
        TickFeedRESTAdapter(api_key="secret", rights_evidence_ref=" ", rights_status="research_approved")


def test_rejects_naive_clock_and_invalid_page_limits():
    source, _ = adapter({"symbol": "XAUUSD", "count": 0, "truncated": False, "ticks": []})
    with pytest.raises(ValueError, match="limit"):
        source.fetch_tick_page(limit=10_001)
    source._clock = lambda: datetime(2026, 12, 11, 12, 0)
    with pytest.raises(ValueError, match="timezone-aware"):
        source.fetch_tick_page()


def test_fetch_live_quote_preserves_snapshot_as_separate_feed_event():
    payload = {
        "symbol": "XAUUSD",
        "bid": 3718.89,
        "ask": 3719.04,
        "spread": 0.15,
        "tick_time": "2026-12-11T20:09:53.882Z",
        "age_seconds": 0.558,
        "freshness": "fresh",
        "market_open": True,
        "source": "live",
    }
    source, opener = adapter(payload)

    event = source.fetch_live_quote()

    assert event.observation.provider == "TickFeed"
    assert event.observation.feed_id == "tickfeed-rest-live-price"
    assert event.observation.instrument == "XAUUSD"
    assert event.observation.market_type == "spot_otc"
    assert event.observation.bid == Decimal("3718.89")
    assert event.observation.ask == Decimal("3719.04")
    assert event.observation.source_timestamp == datetime(2026, 12, 11, 20, 9, 53, 882000, tzinfo=UTC)
    assert event.observation.received_at == RECEIVED
    assert event.payload == json.dumps(payload, separators=(",", ":")).encode()
    assert event.source_event_id is None
    assert opener.request.full_url.endswith("/v1/price/XAUUSD")


@pytest.mark.parametrize("payload", [
    {"symbol": "XAGUSD", "bid": 1, "ask": 2, "tick_time": "2026-12-11T12:00:00Z", "age_seconds": 0},
    {"symbol": "XAUUSD", "bid": 4200, "ask": 4199, "tick_time": "2026-12-11T12:00:00Z", "age_seconds": 0},
    {"symbol": "XAUUSD", "bid": 4200, "ask": 4201, "tick_time": "2026-12-11T12:00:00Z", "age_seconds": -1},
    {"symbol": "XAUUSD", "bid": 4200, "ask": 4201, "tick_time": "2026-12-11T12:00:00Z", "age_seconds": "0"},
])
def test_fetch_live_quote_rejects_invalid_snapshot(payload):
    source, _ = adapter(payload)
    with pytest.raises(TickFeedAPIError):
        source.fetch_live_quote()


def test_http_errors_expose_only_allowlisted_provider_code_not_response_body():
    from urllib.error import HTTPError

    error_body = json.dumps({
        "error": {
            "code": "unauthorized",
            "message": "request rejected; echoed-secret=test-secret",
        }
    }).encode()

    def unauthorized(request, *, timeout):
        raise HTTPError(
            request.full_url, 401, "Unauthorized", {}, BytesIO(error_body)
        )

    source = TickFeedRESTAdapter(
        api_key="test-secret",
        rights_evidence_ref="supplier-approval-record",
        rights_status="research_approved",
        opener=unauthorized,
        clock=lambda: RECEIVED,
    )

    with pytest.raises(TickFeedAPIError, match="HTTP 401 \\(unauthorized\\)") as caught:
        source.fetch_tick_page()

    assert caught.value.status_code == 401
    assert caught.value.provider_code == "unauthorized"
    assert "test-secret" not in str(caught.value)
    assert "echoed-secret" not in str(caught.value)


def test_http_error_with_unrecognized_code_does_not_echo_provider_text():
    from urllib.error import HTTPError

    def rejected(request, *, timeout):
        raise HTTPError(
            request.full_url, 403, "Forbidden", {},
            BytesIO(b'{"error":{"code":"unknown","message":"private detail"}}'),
        )

    source = TickFeedRESTAdapter(
        api_key="test-secret",
        rights_evidence_ref="supplier-approval-record",
        rights_status="research_approved",
        opener=rejected,
        clock=lambda: RECEIVED,
    )

    with pytest.raises(TickFeedAPIError, match="HTTP 403") as caught:
        source.fetch_tick_page()

    assert caught.value.status_code == 403
    assert caught.value.provider_code is None
    assert "private detail" not in str(caught.value)
