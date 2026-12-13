from datetime import datetime, timedelta, timezone

import pytest

from app.intelligence.macro_event_context import MacroCalendarEvent, MacroEventCalendar

UTC = timezone.utc
T0 = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)


def event(event_id, seconds, *, received=0, published=None, importance="high"):
    return MacroCalendarEvent(
        provider="calendar-a", event_id=event_id, region="US",
        category="central_bank", title="Policy rate decision",
        scheduled_at=T0 + timedelta(seconds=seconds),
        published_at=T0 + timedelta(seconds=published) if published is not None else None,
        received_at=T0 + timedelta(seconds=received), importance=importance,
        rights_status="research_approved", rights_evidence_ref="synthetic-calendar-rights",
    )


def test_upcoming_release_and_post_event_windows_are_classified():
    calendar = MacroEventCalendar(
        pre_event_window=timedelta(minutes=30),
        release_window=timedelta(minutes=2),
        post_event_window=timedelta(minutes=15),
    )
    result = calendar.snapshot(
        [event("upcoming", 600), event("imminent", 60), event("released", -180)],
        event_time=T0, availability_time=T0 + timedelta(seconds=1),
    )
    phases = {item.event_id: item.phase for item in result.events}
    assert phases == {
        "upcoming": "PRE_EVENT", "imminent": "RELEASE_WINDOW", "released": "POST_EVENT",
    }
    assert result.diagnostic_only is True


def test_schedule_is_available_causally_but_future_publication_is_hidden():
    result = MacroEventCalendar().snapshot(
        [event("known-schedule", 3600, received=-3600, published=30)],
        event_time=T0, availability_time=T0 + timedelta(seconds=10),
    )
    item = result.events[0]
    assert item.phase == "CLEAR"
    assert item.published is False
    assert item.published_at is None


def test_late_calendar_event_is_excluded_by_availability_clock():
    result = MacroEventCalendar().snapshot(
        [event("late", 30, received=20)],
        event_time=T0 + timedelta(seconds=10),
        availability_time=T0 + timedelta(seconds=10),
    )
    assert result.events == ()
    assert result.excluded_late_event_ids == ("late",)


def test_published_event_value_is_visible_only_after_publication_timestamp():
    before = MacroEventCalendar().snapshot(
        [event("release", 0, received=-10, published=5)],
        event_time=T0, availability_time=T0 + timedelta(seconds=4),
    )
    after = MacroEventCalendar().snapshot(
        [event("release", 0, received=-10, published=5)],
        event_time=T0, availability_time=T0 + timedelta(seconds=5),
    )
    assert before.events[0].published is False
    assert after.events[0].published is True


def test_duplicate_ids_unapproved_rights_and_capacity_fail_closed():
    with pytest.raises(ValueError, match="duplicate"):
        MacroEventCalendar().snapshot([event("same", 1), event("same", 2)],
                                      event_time=T0, availability_time=T0)
    with pytest.raises(PermissionError):
        MacroCalendarEvent(
            provider="calendar-a", event_id="bad", region="US", category="rates",
            title="Rate decision", scheduled_at=T0, published_at=None, received_at=T0,
            importance="high", rights_status="pending", rights_evidence_ref="evidence",
        )
    with pytest.raises(ValueError, match="capacity"):
        MacroEventCalendar(max_events=1).snapshot(
            [event("one", 1), event("two", 2)], event_time=T0, availability_time=T0,
        )
