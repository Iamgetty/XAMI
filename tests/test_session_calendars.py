from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from app.intelligence.cross_market import GoldMarketObservation
from app.intelligence.session_calendars import MarketSessionClosed, TickFeedMetalsSessionCalendar

NY = ZoneInfo("America/New_York")


def observation(local_time, *, provider="tickfeed", instrument="XAUUSD", market_type="spot_otc", contract_month=None):
    return GoldMarketObservation(
        provider=provider, feed_id="tickfeed-xauusd", instrument=instrument, market_type=market_type,\n        contract_month=contract_month,
        source_timestamp=local_time.astimezone(timezone.utc),
        received_at=local_time.astimezone(timezone.utc),
        bid="2000.00", ask="2000.10", currency="USD", quote_unit="USD/oz",
        rights_status="research_approved", rights_evidence_ref="test-only-fixture",
    )


def test_sunday_open_and_weekly_session_id():
    calendar = TickFeedMetalsSessionCalendar()
    sunday_open = datetime(2026, 12, 6, 18, 0, tzinfo=NY)
    monday_midday = datetime(2026, 12, 7, 12, 0, tzinfo=NY)
    assert calendar(observation(sunday_open)) == "tickfeed-metals-week-2026-12-06"
    assert calendar(observation(monday_midday)) == "tickfeed-metals-week-2026-12-06"


def test_daily_break_is_closed_but_next_open_remains_same_weekly_session():
    calendar = TickFeedMetalsSessionCalendar()
    monday_before_break = datetime(2026, 12, 7, 16, 59, tzinfo=NY)
    monday_break = datetime(2026, 12, 7, 17, 30, tzinfo=NY)
    monday_reopen = datetime(2026, 12, 7, 18, 0, tzinfo=NY)
    assert calendar(observation(monday_before_break)) == "tickfeed-metals-week-2026-12-06"
    with pytest.raises(MarketSessionClosed, match="daily break"):
        calendar(observation(monday_break))
    assert calendar(observation(monday_reopen)) == "tickfeed-metals-week-2026-12-06"


def test_friday_close_sunday_preopen_and_saturday_are_closed():
    calendar = TickFeedMetalsSessionCalendar()
    for local_time in (
        datetime(2026, 12, 11, 17, 0, tzinfo=NY),
        datetime(2026, 12, 12, 12, 0, tzinfo=NY),
        datetime(2026, 12, 13, 17, 59, tzinfo=NY),
    ):
        with pytest.raises(MarketSessionClosed):
            calendar(observation(local_time))


def test_calendar_handles_new_york_daylight_saving_transition():
    calendar = TickFeedMetalsSessionCalendar()
    winter_open = datetime(2026, 1, 4, 18, 0, tzinfo=NY)
    summer_open = datetime(2026, 7, 5, 18, 0, tzinfo=NY)
    assert calendar(observation(winter_open)) == "tickfeed-metals-week-2026-01-04"
    assert calendar(observation(summer_open)) == "tickfeed-metals-week-2026-07-05"
    assert winter_open.utcoffset().total_seconds() == -5 * 3600
    assert summer_open.utcoffset().total_seconds() == -4 * 3600


def test_calendar_rejects_wrong_provider_or_instrument_class():
    calendar = TickFeedMetalsSessionCalendar()
    at = datetime(2026, 12, 7, 12, 0, tzinfo=NY)
    with pytest.raises(ValueError, match="provider=tickfeed"):
        calendar(observation(at, provider="other"))
    with pytest.raises(ValueError, match="spot/OTC XAUUSD"):
        calendar(observation(at, market_type="gold_future", instrument="GCZ26", contract_month="2026-12"))