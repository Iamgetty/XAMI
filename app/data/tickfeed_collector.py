"""Incremental TickFeed history collector with overlap and request-budget guards.

TickFeed currently documents a REST tick-history endpoint, not a push stream.
This collector is caller-scheduled: each poll retrieves all recorded ticks in a
bounded overlapping window, follows provider pagination exactly, and suppresses
already-seen overlap observations without collapsing distinct same-ms ticks.
"""
from __future__ import annotations

from collections import Counter, deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Callable

from app.data.approved_source_registry import ProviderEvent
from app.data.tickfeed_adapter import TickFeedRESTAdapter


class TickFeedRateBudgetExceeded(RuntimeError):
    """Raised before a request would exceed the configured rolling-minute budget."""


@dataclass(frozen=True, slots=True)
class TickFeedPollResult:
    events: tuple[ProviderEvent, ...]
    fetched_count: int
    duplicate_overlap_count: int
    request_count: int
    window_start: datetime
    window_end: datetime
    next_cursor: datetime


class TickFeedIncrementalCollector:
    """Caller-driven REST collector; it does not create a background thread.

    The cursor intentionally overlaps prior source time to recover late-arriving
    history. Exact (millisecond timestamp, bid, ask) multiplicities in the
    overlap are remembered, so same-ms distinct quotes remain distinct. TickFeed
    exposes no per-tick sequence ID, therefore an identical same-ms quote that
    is inserted late cannot be distinguished perfectly from a replayed copy.
    """

    def __init__(
        self,
        adapter: TickFeedRESTAdapter,
        *,
        start_time: datetime,
        overlap: timedelta = timedelta(seconds=3),
        page_limit: int = 10_000,
        max_requests_per_minute: int = 90,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if not callable(getattr(adapter, "fetch_tick_page", None)):
            raise TypeError("adapter must provide fetch_tick_page")
        self._validate_time(start_time, "start_time")
        if overlap < timedelta(milliseconds=1):
            raise ValueError("overlap must be at least one millisecond")
        if isinstance(page_limit, bool) or not isinstance(page_limit, int) or not 1 <= page_limit <= 10_000:
            raise ValueError("page_limit must be between 1 and 10000")
        if isinstance(max_requests_per_minute, bool) or not isinstance(max_requests_per_minute, int) or not 1 <= max_requests_per_minute <= 120:
            raise ValueError("max_requests_per_minute must be between 1 and TickFeed's 120-request limit")
        self.adapter = adapter
        self.overlap = overlap
        self.page_limit = page_limit
        self.max_requests_per_minute = max_requests_per_minute
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._cursor = self._millisecond(start_time)
        self._seen: Counter[tuple[str, str, str]] = Counter()
        self._requests: deque[datetime] = deque()

    @staticmethod
    def _validate_time(value: datetime, name: str) -> None:
        if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(f"{name} must be timezone-aware")

    @staticmethod
    def _millisecond(value: datetime) -> datetime:
        return value.astimezone(timezone.utc).replace(microsecond=(value.astimezone(timezone.utc).microsecond // 1000) * 1000)

    @property
    def cursor(self) -> datetime:
        return self._cursor

    def _reserve_request(self, now: datetime) -> None:
        cutoff = now - timedelta(seconds=60)
        while self._requests and self._requests[0] <= cutoff:
            self._requests.popleft()
        if len(self._requests) >= self.max_requests_per_minute:
            raise TickFeedRateBudgetExceeded("TickFeed rolling-minute request budget exhausted")
        self._requests.append(now)

    @staticmethod
    def _signature(event: ProviderEvent) -> tuple[str, str, str]:
        observation = event.observation
        stamp = TickFeedIncrementalCollector._millisecond(observation.source_timestamp).isoformat()
        return stamp, str(Decimal(str(observation.bid))), str(Decimal(str(observation.ask)))

    def poll_once(self, *, end_time: datetime | None = None) -> TickFeedPollResult:
        """Fetch one bounded source-time window, following all provider pages."""
        now = self._clock()
        self._validate_time(now, "clock")
        now = self._millisecond(now)
        end = self._millisecond(end_time) if end_time is not None else now
        self._validate_time(end, "end_time")
        if end <= self._cursor:
            raise ValueError("end_time must be later than the current cursor")

        window_start = max(self._cursor - self.overlap, datetime.min.replace(tzinfo=timezone.utc))
        page_start = window_start
        fetched: list[ProviderEvent] = []
        request_count = 0
        while True:
            request_now = self._clock()
            self._validate_time(request_now, "clock")
            self._reserve_request(request_now.astimezone(timezone.utc))
            page = self.adapter.fetch_tick_page(
                since=page_start, end=end, limit=self.page_limit
            )
            request_count += 1
            fetched.extend(page.events)
            if not page.truncated:
                break
            if page.next_start_time is None:
                raise RuntimeError("TickFeed truncated page omitted its continuation cursor")
            next_start = self.adapter._parse_time(page.next_start_time, "next_start_time")
            if next_start <= page_start:
                raise RuntimeError("TickFeed pagination cursor did not advance")
            page_start = next_start

        # The provider returns chronological ticks. Suppress only multiplicities
        # already observed in the overlapping portion; do not set-deduplicate.
        emitted: list[ProviderEvent] = []
        current_counts: Counter[tuple[str, str, str]] = Counter()
        for event in fetched:
            signature = self._signature(event)
            source_time = event.observation.source_timestamp.astimezone(timezone.utc)
            if source_time < self._cursor and self._seen[signature] > 0:
                self._seen[signature] -= 1
                continue
            if source_time == self._cursor and self._seen[signature] > 0:
                self._seen[signature] -= 1
                continue
            emitted.append(event)
            current_counts[signature] += 1

        # Keep signatures only inside the next overlap window. The event-time
        # cursor advances monotonically even when the market has no new ticks.
        next_cursor = max(self._cursor, end - self.overlap)
        cutoff = next_cursor - self.overlap
        self._seen = Counter({
            signature: count for signature, count in (self._seen + current_counts).items()
            if datetime.fromisoformat(signature[0]) >= cutoff
        })
        self._cursor = next_cursor
        return TickFeedPollResult(
            events=tuple(emitted), fetched_count=len(fetched),
            duplicate_overlap_count=len(fetched) - len(emitted),
            request_count=request_count, window_start=window_start,
            window_end=end, next_cursor=next_cursor,
        )
