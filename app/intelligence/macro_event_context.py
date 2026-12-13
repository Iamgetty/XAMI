"""Causal macro-calendar event-window diagnostics.

This module records scheduled-event timing and source availability. It does not
infer market direction, ingest news text, or alter BUY/SELL/NO_TRADE decisions.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal


def _utc(value: datetime, name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware")
    return value.astimezone(timezone.utc)


@dataclass(frozen=True, slots=True)
class MacroCalendarEvent:
    provider: str
    event_id: str
    region: str
    category: str
    title: str
    scheduled_at: datetime
    published_at: datetime | None
    received_at: datetime
    importance: Literal["low", "medium", "high"]
    rights_status: Literal["research_approved", "commercial_approved"]
    rights_evidence_ref: str

    def __post_init__(self) -> None:
        for value, name in (
            (self.provider, "provider"), (self.event_id, "event_id"),
            (self.region, "region"), (self.category, "category"),
            (self.title, "title"), (self.rights_evidence_ref, "rights_evidence_ref"),
        ):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} is required")
        if self.importance not in ("low", "medium", "high"):
            raise ValueError("unsupported event importance")
        if self.rights_status not in ("research_approved", "commercial_approved"):
            raise PermissionError("macro event research requires approved data rights")
        object.__setattr__(self, "scheduled_at", _utc(self.scheduled_at, "scheduled_at"))
        object.__setattr__(self, "received_at", _utc(self.received_at, "received_at"))
        if self.published_at is not None:
            object.__setattr__(self, "published_at", _utc(self.published_at, "published_at"))
            if self.published_at < self.scheduled_at - timedelta(days=1):
                raise ValueError("published_at is implausibly earlier than scheduled_at")


@dataclass(frozen=True, slots=True)
class MacroEventWindow:
    provider: str
    event_id: str
    region: str
    category: str
    title: str
    importance: str
    scheduled_at: datetime
    seconds_until_event: float
    phase: Literal["PRE_EVENT", "RELEASE_WINDOW", "POST_EVENT", "CLEAR"]
    published: bool
    published_at: datetime | None


@dataclass(frozen=True, slots=True)
class MacroEventSnapshot:
    event_time: datetime
    availability_time: datetime
    events: tuple[MacroEventWindow, ...]
    excluded_late_event_ids: tuple[str, ...]
    diagnostic_only: Literal[True] = True


class MacroEventCalendar:
    def __init__(self, *, pre_event_window: timedelta = timedelta(minutes=30),
                 release_window: timedelta = timedelta(minutes=2),
                 post_event_window: timedelta = timedelta(minutes=15),
                 max_events: int = 500) -> None:
        if (pre_event_window < timedelta(0) or release_window < timedelta(0)
                or post_event_window < timedelta(0)):
            raise ValueError("event windows cannot be negative")
        if isinstance(max_events, bool) or not isinstance(max_events, int) or max_events < 1:
            raise ValueError("max_events must be a positive integer")
        self.pre_event_window = pre_event_window
        self.release_window = release_window
        self.post_event_window = post_event_window
        self.max_events = max_events

    def snapshot(self, events: tuple[MacroCalendarEvent, ...] | list[MacroCalendarEvent], *,
                 event_time: datetime, availability_time: datetime) -> MacroEventSnapshot:
        event_time = _utc(event_time, "event_time")
        availability_time = _utc(availability_time, "availability_time")
        if availability_time < event_time:
            raise ValueError("availability_time cannot precede event_time")
        if len(events) > self.max_events:
            raise ValueError("macro event snapshot exceeds configured capacity")
        visible = []
        late = []
        seen = set()
        for item in events:
            if item.event_id in seen:
                raise ValueError("duplicate macro event identity")
            seen.add(item.event_id)
            if item.received_at > availability_time:
                late.append(item.event_id)
                continue
            seconds = (item.scheduled_at - event_time).total_seconds()
            if seconds > self.pre_event_window.total_seconds():
                phase = "CLEAR"
            elif seconds > self.release_window.total_seconds():
                phase = "PRE_EVENT"
            elif seconds >= -self.release_window.total_seconds():
                phase = "RELEASE_WINDOW"
            elif seconds >= -self.post_event_window.total_seconds():
                phase = "POST_EVENT"
            else:
                phase = "CLEAR"
            published = item.published_at is not None and item.published_at <= availability_time
            visible.append(MacroEventWindow(
                item.provider, item.event_id, item.region, item.category, item.title,
                item.importance, item.scheduled_at, seconds, phase, published,
                item.published_at if published else None,
            ))
        visible.sort(key=lambda item: (item.scheduled_at, item.provider, item.event_id))
        return MacroEventSnapshot(event_time, availability_time, tuple(visible),
                                  tuple(sorted(late)))
