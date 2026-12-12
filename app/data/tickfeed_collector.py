"""Incremental TickFeed history collector with overlap and durable recovery."""
from __future__ import annotations

from collections import Counter, deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Callable

from app.data.approved_source_registry import ProviderEvent
from app.data.tickfeed_adapter import TickFeedRESTAdapter
from app.data.tickfeed_checkpoint import TickFeedCheckpointStore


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
    """Caller-driven REST collector; no timer or background worker is created.

    When a checkpoint store is configured, callers must archive every event in a
    poll result and then call acknowledge_archived(result). This gives at-least-
    once recovery: a crash before acknowledgement replays overlap rather than
    advancing the durable cursor past data that may not have been archived.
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
        checkpoint_store: TickFeedCheckpointStore | None = None,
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
        self._floor = self._cursor
        self._seen: Counter[tuple[str, str, str]] = Counter()
        self._requests: deque[datetime] = deque()
        self.checkpoint_store = checkpoint_store
        self._pending_result: TickFeedPollResult | None = None
        self._pending_state = None
        self._checkpoint_identity = None
        if checkpoint_store is not None:
            identity = tuple(getattr(adapter, name, None) for name in ("provider", "feed_id", "instrument"))
            if not all(isinstance(value, str) and value.strip() for value in identity):
                raise ValueError("checkpointed adapters must expose provider, feed_id and instrument")
            self._checkpoint_identity = identity
            saved = checkpoint_store.load(provider=identity[0], feed_id=identity[1], instrument=identity[2])
            if saved is not None:
                self._cursor = saved["cursor"]
                self._floor = saved["floor"]
                self._seen = saved["seen"]
                self._requests = deque(saved["requests"])

    @staticmethod
    def _validate_time(value: datetime, name: str) -> None:
        if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(f"{name} must be timezone-aware")

    @staticmethod
    def _millisecond(value: datetime) -> datetime:
        utc = value.astimezone(timezone.utc)
        return utc.replace(microsecond=(utc.microsecond // 1000) * 1000)

    @property
    def cursor(self) -> datetime:
        return self._cursor

    @property
    def pending_result(self) -> TickFeedPollResult | None:
        """Unacknowledged poll; callers can retry its archival after a failure."""
        return self._pending_result

    def acknowledge_archived(self, result: TickFeedPollResult) -> None:
        """Persist progress only after the caller has archived every returned event."""
        if self.checkpoint_store is None:
            raise RuntimeError("no checkpoint store is configured")
        if result is not self._pending_result or self._pending_state is None:
            raise ValueError("result is not the collector's pending poll")
        provider, feed_id, instrument = self._checkpoint_identity
        state = self._pending_state
        self.checkpoint_store.save(
            provider=provider, feed_id=feed_id, instrument=instrument,
            cursor=state["cursor"], floor=state["floor"], seen=state["seen"],
            requests=state["requests"],
        )
        self._pending_result = None
        self._pending_state = None

    def _reserve_request(self, now: datetime) -> None:
        cutoff = now - timedelta(seconds=60)
        while self._requests and self._requests[0] <= cutoff:
            self._requests.popleft()
        if len(self._requests) >= self.max_requests_per_minute:
            raise TickFeedRateBudgetExceeded("TickFeed rolling-minute request budget exhausted")
        self._requests.append(now)
        # Persist each reservation before the outbound request so a process
        # restart cannot reset the provider's rolling-minute rate budget.
        if self.checkpoint_store is not None:
            provider, feed_id, instrument = self._checkpoint_identity
            self.checkpoint_store.save(
                provider=provider, feed_id=feed_id, instrument=instrument,
                cursor=self._cursor, floor=self._floor, seen=self._seen.copy(),
                requests=tuple(self._requests),
            )

    @staticmethod
    def _signature(event: ProviderEvent) -> tuple[str, str, str]:
        observation = event.observation
        stamp = TickFeedIncrementalCollector._millisecond(observation.source_timestamp).isoformat()
        return stamp, str(Decimal(str(observation.bid))), str(Decimal(str(observation.ask)))

    def poll_once(self, *, end_time: datetime | None = None) -> TickFeedPollResult:
        """Fetch one bounded source-time window, following all provider pages."""
        if self.checkpoint_store is not None and self._pending_result is not None:
            raise RuntimeError("archive and acknowledge the pending poll before polling again")
        now = self._clock()
        self._validate_time(now, "clock")
        now = self._millisecond(now)
        if end_time is not None:
            self._validate_time(end_time, "end_time")
        end = self._millisecond(end_time) if end_time is not None else now
        if end <= self._cursor:
            raise ValueError("end_time must be later than the current cursor")

        window_start = max(self._cursor - self.overlap, self._floor)
        page_start = window_start
        fetched: list[ProviderEvent] = []
        request_count = 0
        while True:
            request_now = self._clock()
            self._validate_time(request_now, "clock")
            self._reserve_request(request_now.astimezone(timezone.utc))
            page = self.adapter.fetch_tick_page(since=page_start, end=end, limit=self.page_limit)
            request_count += 1
            # Treat the provider's requested interval as a hard trust boundary.
            # Out-of-window rows can otherwise leak future data into replay or
            # silently skip history when a provider pagination cursor is faulty.
            for event in page.events:
                source_time = event.observation.source_timestamp
                if source_time < page_start or source_time > end:
                    raise RuntimeError("TickFeed returned an event outside the requested page window")
            fetched.extend(page.events)
            if not page.truncated:
                break
            if page.next_start_time is None:
                raise RuntimeError("TickFeed truncated page omitted its continuation cursor")
            next_start = self.adapter._parse_time(page.next_start_time, "next_start_time")
            if next_start <= page_start:
                raise RuntimeError("TickFeed pagination cursor did not advance")
            if next_start > end:
                raise RuntimeError("TickFeed pagination cursor advanced beyond the requested window")
            page_start = next_start

        emitted: list[ProviderEvent] = []
        current_counts: Counter[tuple[str, str, str]] = Counter()
        previously_seen = self._seen.copy()
        for event in fetched:
            signature = self._signature(event)
            current_counts[signature] += 1
            if previously_seen[signature] > 0:
                previously_seen[signature] -= 1
                continue
            emitted.append(event)

        next_cursor = max(self._cursor, end - self.overlap)
        cutoff = next_cursor - self.overlap
        next_seen = Counter({
            signature: count for signature, count in current_counts.items()
            if datetime.fromisoformat(signature[0]) >= cutoff
        })
        result = TickFeedPollResult(
            events=tuple(emitted), fetched_count=len(fetched),
            duplicate_overlap_count=len(fetched) - len(emitted),
            request_count=request_count, window_start=window_start,
            window_end=end, next_cursor=next_cursor,
        )
        self._cursor = next_cursor
        self._seen = next_seen
        if self.checkpoint_store is not None:
            self._pending_result = result
            self._pending_state = {
                "cursor": self._cursor, "floor": self._floor,
                "seen": self._seen.copy(), "requests": tuple(self._requests),
            }
        return result
