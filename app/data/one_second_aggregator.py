"""Deterministic per-feed UTC one-second quote snapshots.

This module is an in-memory aggregation primitive. It does not schedule timers,
connect to providers, persist events, or claim that a provider emits every tick.
"""
from __future__ import annotations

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
    value = _utc(value, "timestamp")
    return value.replace(microsecond=0)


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
    """Build per-provider/feed snapshots from normalized XAUUSD quote events.

    Buckets use receive time, because this is an operational live-processing
    cadence. Source time is retained for chronology and delivery-latency checks.
    Events are never merged across provider/feed identities.
    """

    def __init__(self) -> None:
        self._buckets: dict[tuple[str, str, datetime], list[NormalizedQuote]] = {}
        self._last_source_time: dict[tuple[str, str], datetime] = {}
        self._last_received: dict[tuple[str, str], datetime] = {}
        self._received_history: dict[tuple[str, str], list[datetime]] = {}
        self._seen_sequences: dict[tuple[str, str], set[str]] = {}
        self._event_flags: dict[tuple[str, str, datetime], set[str]] = {}

    def ingest(self, quote: NormalizedQuote) -> None:
        if quote.received_at is None:
            raise ValueError("received_at is required for one-second aggregation")
        received = _utc(quote.received_at, "received_at")
        key = (quote.provider, quote.feed_id)
        bucket_key = (quote.provider, quote.feed_id, _second_floor(received))
        self._buckets.setdefault(bucket_key, []).append(quote)
        self._received_history.setdefault(key, []).append(received)
        flags = self._event_flags.setdefault(bucket_key, set())

        previous_source = self._last_source_time.get(key)
        if previous_source is not None and quote.source_timestamp < previous_source:
            flags.add("out_of_order_source_timestamp")
        if previous_source is None or quote.source_timestamp > previous_source:
            self._last_source_time[key] = quote.source_timestamp

        previous_received = self._last_received.get(key)
        if previous_received is not None and received < previous_received:
            flags.add("out_of_order_receive_timestamp")
        if previous_received is None or received > previous_received:
            self._last_received[key] = received

        if quote.sequence_id:
            seen = self._seen_sequences.setdefault(key, set())
            if quote.sequence_id in seen:
                flags.add("duplicate_sequence_id")
            else:
                seen.add(quote.sequence_id)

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
        events = sorted(
            self._buckets.get(bucket_key, []),
            key=lambda item: _utc(item.received_at, "received_at"),
        )
        eligible_received = [value for value in self._received_history.get(key, []) if value <= created]
        last_received = max(eligible_received) if eligible_received else None
        stale = last_received is None or created - last_received > stale_after
        flags = set(self._event_flags.get(bucket_key, set()))
        if not events:
            status = "EMPTY"
            flags.add("no_events_in_interval")
            if stale:
                flags.add("feed_stale")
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
        status = "STALE" if stale else "OK"
        return QuoteSnapshot(
            provider=provider,
            feed_id=feed_id,
            instrument="XAUUSD",
            interval_start=start,
            interval_end=end,
            created_at=created,
            status=status,
            stale=stale,
            event_count=len(events),
            first_bid=events[0].bid,
            last_bid=events[-1].bid,
            first_ask=events[0].ask,
            last_ask=events[-1].ask,
            last_midpoint=mids[-1],
            bid_high=max(bids),
            bid_low=min(bids),
            ask_high=max(asks),
            ask_low=min(asks),
            midpoint_high=max(mids),
            midpoint_low=min(mids),
            spread_min=min(spreads),
            spread_max=max(spreads),
            spread_mean=sum(spreads, Decimal("0")) / Decimal(len(spreads)),
            first_source_timestamp=events[0].source_timestamp,
            last_source_timestamp=events[-1].source_timestamp,
            last_received_at=max(_utc(item.received_at, "received_at") for item in events),
            max_delivery_latency=max(latencies),
            sequence_ids=tuple(item.sequence_id for item in events if item.sequence_id),
            flags=tuple(sorted(flags)),
        )
