"""Bounded provider/feed health state for incoming XAUUSD observations.

This component observes events supplied by a transport; it does not connect,
poll, reconnect or infer global OTC gold market health.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum


class FeedHealthStatus(str, Enum):
    UNKNOWN = "UNKNOWN"
    HEALTHY = "HEALTHY"
    DEGRADED = "DEGRADED"
    STALE = "STALE"
    DISCONNECTED = "DISCONNECTED"
    RECOVERING = "RECOVERING"


@dataclass(frozen=True, slots=True)
class FeedHealthSnapshot:
    provider: str
    feed_id: str
    status: FeedHealthStatus
    observed_events: int
    last_received_at: datetime | None
    age: timedelta | None
    last_delivery_latency: timedelta | None
    max_delivery_latency: timedelta | None
    source_clock_aligned: bool
    out_of_order_events: int
    consecutive_recovery_events: int
    last_issue: str | None


@dataclass(slots=True)
class _FeedState:
    observed_events: int = 0
    last_received_at: datetime | None = None
    last_delivery_latency: timedelta | None = None
    max_delivery_latency: timedelta | None = None
    out_of_order_events: int = 0
    last_issue: str | None = None
    explicitly_disconnected: bool = False
    recovering: bool = False
    consecutive_recovery_events: int = 0
    degraded: bool = False


def _utc(value: datetime, field: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field} must be timezone-aware")
    return value.astimezone(timezone.utc)


class FeedHealthMonitor:
    """Constant-memory state per registered provider/feed, with a global cap."""

    def __init__(
        self,
        *,
        max_feeds: int = 32,
        stale_after: timedelta = timedelta(seconds=2),
        disconnect_after: timedelta = timedelta(seconds=10),
        max_delivery_latency: timedelta = timedelta(seconds=1),
        source_clock_offset: timedelta | None = None,
        recovery_events: int = 3,
    ) -> None:
        if not isinstance(max_feeds, int) or isinstance(max_feeds, bool) or max_feeds < 1:
            raise ValueError("max_feeds must be a positive integer")
        if stale_after <= timedelta(0):
            raise ValueError("stale_after must be positive")
        if disconnect_after <= stale_after:
            raise ValueError("disconnect_after must be greater than stale_after")
        if max_delivery_latency < timedelta(0):
            raise ValueError("max_delivery_latency must be non-negative")
        if not isinstance(recovery_events, int) or isinstance(recovery_events, bool) or recovery_events < 1:
            raise ValueError("recovery_events must be a positive integer")
        self.max_feeds = max_feeds
        self.stale_after = stale_after
        self.disconnect_after = disconnect_after
        self.max_delivery_latency = max_delivery_latency
        if source_clock_offset is not None and not isinstance(source_clock_offset, timedelta):
            raise ValueError("source_clock_offset must be a timedelta or None")
        self.source_clock_offset = source_clock_offset
        self.recovery_events = recovery_events
        self._feeds: dict[tuple[str, str], _FeedState] = {}

    def register_feed(self, provider: str, feed_id: str) -> None:
        key = self._key(provider, feed_id)
        if key in self._feeds:
            return
        if len(self._feeds) >= self.max_feeds:
            raise RuntimeError("registered feed capacity reached; no feed state was evicted")
        self._feeds[key] = _FeedState()

    def mark_disconnected(
        self, provider: str, feed_id: str, *, observed_at: datetime
    ) -> None:
        state = self._state(provider, feed_id)
        _utc(observed_at, "observed_at")
        state.explicitly_disconnected = True
        state.recovering = False
        state.consecutive_recovery_events = 0
        state.last_issue = "transport_disconnected"

    def observe(
        self,
        provider: str,
        feed_id: str,
        *,
        source_timestamp: datetime,
        received_at: datetime,
    ) -> FeedHealthSnapshot:
        state = self._state(provider, feed_id)
        source = _utc(source_timestamp, "source_timestamp")
        received = _utc(received_at, "received_at")
        # source_clock_offset means (local receive clock - provider source clock).
        # Without an independently established offset, source/receive deltas are
        # not trustworthy delivery-latency measurements.
        latency = (
            received - (source + self.source_clock_offset)
            if self.source_clock_offset is not None else None
        )
        previous_received = state.last_received_at
        out_of_order = previous_received is not None and received < previous_received
        if out_of_order:
            state.out_of_order_events += 1

        offline_gap = (
            previous_received is not None
            and received - previous_received >= self.disconnect_after
        )
        was_offline = state.explicitly_disconnected or offline_gap
        state.observed_events += 1
        state.last_delivery_latency = latency
        if state.max_delivery_latency is None or latency > state.max_delivery_latency:
            state.max_delivery_latency = latency
        if previous_received is None or received > previous_received:
            state.last_received_at = received

        issue = None
        if latency is not None and latency < timedelta(0):
            issue = "negative_delivery_latency_after_clock_alignment"
        elif latency is not None and latency > self.max_delivery_latency:
            issue = "delivery_latency_exceeded"
        elif out_of_order:
            issue = "out_of_order_receive_timestamp"

        if issue:
            state.degraded = True
            state.last_issue = issue
            state.consecutive_recovery_events = 0
        else:
            state.degraded = False
            state.last_issue = None
            if was_offline:
                state.recovering = True
                state.explicitly_disconnected = False
                state.consecutive_recovery_events = 1
            elif state.recovering:
                state.consecutive_recovery_events += 1
            if state.recovering and state.consecutive_recovery_events >= self.recovery_events:
                state.recovering = False
                state.explicitly_disconnected = False
                state.consecutive_recovery_events = 0
        if was_offline and issue:
            state.recovering = True
        if not issue and not was_offline and state.recovering:
            # The feed is already in a recovery sequence; keep counting above.
            pass
        if not issue and not state.recovering:
            state.explicitly_disconnected = False

        return self.snapshot(provider, feed_id, now=received)

    def snapshot(
        self, provider: str, feed_id: str, *, now: datetime
    ) -> FeedHealthSnapshot:
        state = self._state(provider, feed_id)
        current = _utc(now, "now")
        last = state.last_received_at
        age = current - last if last is not None else None

        if last is None:
            status = FeedHealthStatus.UNKNOWN
        elif state.explicitly_disconnected:
            status = FeedHealthStatus.DISCONNECTED
        elif age is not None and age >= self.disconnect_after:
            status = FeedHealthStatus.DISCONNECTED
        elif age is not None and age >= self.stale_after:
            status = FeedHealthStatus.STALE
        elif state.degraded:
            status = FeedHealthStatus.DEGRADED
        elif state.recovering:
            status = FeedHealthStatus.RECOVERING
        else:
            status = FeedHealthStatus.HEALTHY

        return FeedHealthSnapshot(
            provider=provider,
            feed_id=feed_id,
            status=status,
            observed_events=state.observed_events,
            last_received_at=last,
            age=age,
            last_delivery_latency=state.last_delivery_latency,
            max_delivery_latency=state.max_delivery_latency,
            source_clock_aligned=self.source_clock_offset is not None,
            out_of_order_events=state.out_of_order_events,
            consecutive_recovery_events=state.consecutive_recovery_events,
            last_issue=state.last_issue,
        )

    def registered_feed_count(self) -> int:
        return len(self._feeds)

    def _state(self, provider: str, feed_id: str) -> _FeedState:
        key = self._key(provider, feed_id)
        try:
            return self._feeds[key]
        except KeyError as exc:
            raise KeyError("feed must be registered before health observations") from exc

    @staticmethod
    def _key(provider: str, feed_id: str) -> tuple[str, str]:
        for value, name in ((provider, "provider"), (feed_id, "feed_id")):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} is required")
        return provider, feed_id
