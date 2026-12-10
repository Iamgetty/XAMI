"""Bounded per-feed UTC one-second quote snapshots.

The aggregator retains only a configured receive-time window and event budget.
Expired history is reported as INCOMPLETE, never disguised as an empty market.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.data.quote_contract import NormalizedQuote

UTC = timezone.utc


def _utc(value: datetime, field: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field} must be timezone-aware")
    return value.astimezone(UTC)


def _second_floor(value: datetime) -> datetime:
    return _utc(value, "timestamp").replace(microsecond=0)


class AggregatorCapacityError(RuntimeError):
    """Raised when a feed exceeds its retained event budget; no event is discarded."""


class QuoteOutsideRetentionWindow(ValueError):
    """Raised when an out-of-order quote is older than the retained time window."""


@dataclass(frozen=True, slots=True)
class QuoteSnapshot:
    provider: str
    feed_id: str
    instrument: str
    interval_start: datetime
    interval_end: datetime
    created_at: datetime
    status: str
    stale: bool
    event_count: int
    first_bid: Decimal | None
    last_bid: Decimal | None
    first_ask: Decimal | None
    last_ask: Decimal | None
    last_midpoint: Decimal | None
    bid_high: Decimal | None
    bid_low: Decimal | None
    ask_high: Decimal | None
    ask_low: Decimal | None
    midpoint_high: Decimal | None
    midpoint_low: Decimal | None
    spread_min: Decimal | None
    spread_max: Decimal | None
    spread_mean: Decimal | None
    first_source_timestamp: datetime | None
    last_source_timestamp: datetime | None
    last_received_at: datetime | None
    max_delivery_latency: timedelta | None
    sequence_ids: tuple[str, ...]
    flags: tuple[str, ...]


class OneSecondAggregator:
    """Build isolated provider/feed snapshots with explicit bounded retention."""

    def __init__(
        self,
        *,
        retention: timedelta = timedelta(minutes=10),
        max_events_per_feed: int = 100_000,
        max_sequence_ids_per_feed: int = 50_000,
    ) -> None:
        if retention.total_seconds() <= 0:
            raise ValueError("retention must be positive")
        for value, name in (
            (max_events_per_feed, "max_events_per_feed"),
            (max_sequence_ids_per_feed, "max_sequence_ids_per_feed"),
        ):
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        self.retention = retention
        self.max_events_per_feed = max_events_per_feed
        self.max_sequence_ids_per_feed = max_sequence_ids_per_feed
        self._buckets: dict[tuple[str, str, datetime], list[NormalizedQuote]] = {}
        self._last_source_time: dict[tuple[str, str], datetime] = {}
        self._last_received: dict[tuple[str, str], datetime] = {}
        self._received_history: dict[tuple[str, str], list[datetime]] = {}
        self._seen_sequences: dict[tuple[str, str], set[str]] = {}
        self._sequence_order: dict[tuple[str, str], deque[str]] = {}
        self._sequence_history_truncated: set[tuple[str, str]] = set()
        self._event_flags: dict[tuple[str, str, datetime], set[str]] = {}
        self._event_count: dict[tuple[str, str], int] = {}
        self._retained_from: dict[tuple[str, str], datetime] = {}
        # Archive event IDs are retained for this aggregator lifetime. Their
        # count is bounded by max_events_per_feed; this makes checkpoint-save
        # retries idempotent without collapsing legitimate identical quotes.
        self._seen_archive_events: dict[tuple[str, str], dict[int, NormalizedQuote]] = {}
        self._archive_event_order: dict[tuple[str, str], deque[int]] = {}

    def _prune(self, key: tuple[str, str], watermark: datetime) -> None:
        cutoff = watermark - self.retention
        expired = [
            bucket_key for bucket_key in self._buckets
            if bucket_key[:2] == key and bucket_key[2] + timedelta(seconds=1) <= cutoff
        ]
        removed = 0
        for bucket_key in expired:
            removed += len(self._buckets.pop(bucket_key))
            self._event_flags.pop(bucket_key, None)
        if removed:
            self._event_count[key] = max(0, self._event_count.get(key, 0) - removed)
        history = self._received_history.get(key, [])
        if history:
            older = [stamp for stamp in history if stamp < cutoff]
            recent = [stamp for stamp in history if stamp >= cutoff]
            # Retain one predecessor as a stale-state anchor for replay snapshots.
            self._received_history[key] = ([max(older)] if older else []) + recent
        self._retained_from[key] = cutoff

    def ingest(self, quote: NormalizedQuote) -> None:
        if quote.received_at is None:
            raise ValueError("received_at is required for one-second aggregation")
        received = _utc(quote.received_at, "received_at")
        key = (quote.provider, quote.feed_id)
        previous_max = self._last_received.get(key)
        watermark = max(received, previous_max) if previous_max is not None else received
        self._prune(key, watermark)
        cutoff = watermark - self.retention
        if received < cutoff:
            raise QuoteOutsideRetentionWindow(
                "quote is older than the retained receive-time window; preserve and replay from raw archive"
            )
        if self._event_count.get(key, 0) >= self.max_events_per_feed:
            raise AggregatorCapacityError(
                "per-feed event budget reached; no quote was discarded; drain or increase capacity"
            )

        bucket_key = (quote.provider, quote.feed_id, _second_floor(received))
        self._buckets.setdefault(bucket_key, []).append(quote)
        self._event_count[key] = self._event_count.get(key, 0) + 1
        self._received_history.setdefault(key, []).append(received)
        flags = self._event_flags.setdefault(bucket_key, set())

        previous_source = self._last_source_time.get(key)
        if previous_source is not None and quote.source_timestamp < previous_source:
            flags.add("out_of_order_source_timestamp")
        if previous_source is None or quote.source_timestamp > previous_source:
            self._last_source_time[key] = quote.source_timestamp

        if previous_max is not None and received < previous_max:
            flags.add("out_of_order_receive_timestamp")
        if previous_max is None or received > previous_max:
            self._last_received[key] = received

        if quote.sequence_id:
            seen = self._seen_sequences.setdefault(key, set())
            order = self._sequence_order.setdefault(key, deque())
            if quote.sequence_id in seen:
                flags.add("duplicate_sequence_id")
            else:
                seen.add(quote.sequence_id)
                order.append(quote.sequence_id)
                if len(order) > self.max_sequence_ids_per_feed:
                    expired_id = order.popleft()
                    seen.discard(expired_id)
                    self._sequence_history_truncated.add(key)


    def ingest_archived(self, event_id: int, quote: NormalizedQuote) -> bool:
        """Ingest one archived event idempotently within this aggregator session.

        Returns False for a repeated event ID with identical normalized content
        while that ID remains in the bounded per-feed deduplication window.
        Reusing an event ID for different content is an integrity error. Distinct
        archive IDs are always distinct observations, even when quote prices and
        payloads are identical. A fresh aggregator rebuilds from the archive.
        """
        if not isinstance(event_id, int) or isinstance(event_id, bool) or event_id < 1:
            raise ValueError("archive event_id must be a positive integer")
        key = (quote.provider, quote.feed_id)
        seen = self._seen_archive_events.setdefault(key, {})
        previous = seen.get(event_id)
        if previous is not None:
            if previous != quote:
                raise ValueError("archive event_id was replayed with different quote content")
            return False
        self.ingest(quote)
        seen[event_id] = quote
        order = self._archive_event_order.setdefault(key, deque())
        order.append(event_id)
        if len(order) > self.max_events_per_feed:
            expired_id = order.popleft()
            seen.pop(expired_id, None)
        return True

    def snapshot(
        self,
        provider: str,
        feed_id: str,
        interval_start: datetime,
        *,
        created_at: datetime,
        stale_after: timedelta = timedelta(seconds=2),
    ) -> QuoteSnapshot:
        start = _utc(interval_start, "interval_start")
        if start.microsecond != 0:
            raise ValueError("interval_start must be aligned to a whole UTC second")
        created = _utc(created_at, "created_at")
        end = start + timedelta(seconds=1)
        if created < end:
            raise ValueError("snapshot can only be created after its interval has ended")
        if stale_after.total_seconds() <= 0:
            raise ValueError("stale_after must be positive")

        key = (provider, feed_id)
        bucket_key = (provider, feed_id, start)
        retained_from = self._retained_from.get(key)
        events = sorted(
            self._buckets.get(bucket_key, []),
            key=lambda item: _utc(item.received_at, "received_at"),
        )
        eligible_received = [
            value for value in self._received_history.get(key, []) if value <= created
        ]
        last_received = max(eligible_received) if eligible_received else None
        stale = last_received is None or created - last_received > stale_after
        flags = set(self._event_flags.get(bucket_key, set()))
        if key in self._sequence_history_truncated:
            flags.add("sequence_history_truncated")

        if retained_from is not None and start < retained_from:
            flags.add("retention_window_expired")
            return self._empty_snapshot(
                provider, feed_id, start, end, created, "INCOMPLETE",
                stale, last_received, flags,
            )

        if not events:
            flags.add("no_events_in_interval")
            if stale:
                flags.add("feed_stale")
            return self._empty_snapshot(
                provider, feed_id, start, end, created, "EMPTY",
                stale, last_received, flags,
            )

        bids = [item.bid for item in events]
        asks = [item.ask for item in events]
        mids = [item.midpoint for item in events]
        spreads = [item.spread for item in events]
        latencies = [
            _utc(item.received_at, "received_at") - item.source_timestamp
            for item in events
        ]
        if any(latency < timedelta(0) for latency in latencies):
            flags.add("negative_delivery_latency_clock_skew")
        if stale:
            flags.add("feed_stale")
        return QuoteSnapshot(
            provider=provider, feed_id=feed_id, instrument="XAUUSD",
            interval_start=start, interval_end=end, created_at=created,
            status="STALE" if stale else "OK", stale=stale,
            event_count=len(events),
            first_bid=events[0].bid, last_bid=events[-1].bid,
            first_ask=events[0].ask, last_ask=events[-1].ask,
            last_midpoint=mids[-1],
            bid_high=max(bids), bid_low=min(bids),
            ask_high=max(asks), ask_low=min(asks),
            midpoint_high=max(mids), midpoint_low=min(mids),
            spread_min=min(spreads), spread_max=max(spreads),
            spread_mean=sum(spreads, Decimal("0")) / Decimal(len(spreads)),
            first_source_timestamp=events[0].source_timestamp,
            last_source_timestamp=events[-1].source_timestamp,
            last_received_at=max(_utc(item.received_at, "received_at") for item in events),
            max_delivery_latency=max(latencies),
            sequence_ids=tuple(item.sequence_id for item in events if item.sequence_id),
            flags=tuple(sorted(flags)),
        )

    @staticmethod
    def _empty_snapshot(
        provider: str,
        feed_id: str,
        start: datetime,
        end: datetime,
        created: datetime,
        status: str,
        stale: bool,
        last_received: datetime | None,
        flags: set[str],
    ) -> QuoteSnapshot:
        return QuoteSnapshot(
            provider=provider, feed_id=feed_id, instrument="XAUUSD",
            interval_start=start, interval_end=end, created_at=created,
            status=status, stale=stale, event_count=0,
            first_bid=None, last_bid=None, first_ask=None, last_ask=None,
            last_midpoint=None, bid_high=None, bid_low=None, ask_high=None,
            ask_low=None, midpoint_high=None, midpoint_low=None,
            spread_min=None, spread_max=None, spread_mean=None,
            first_source_timestamp=None, last_source_timestamp=None,
            last_received_at=last_received, max_delivery_latency=None,
            sequence_ids=(), flags=tuple(sorted(flags)),
        )
