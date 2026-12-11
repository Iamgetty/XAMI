"""Deterministic, causal replay of archived cross-market gold observations.

Archive order is append order, not market chronology. Replay therefore selects
events using both event time and availability time, verifies original payloads,
then orders eligible observations independently within each exact source stream.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from statistics import median
from typing import Iterable, Mapping

from app.data.cross_market_event_store import CrossMarketEventStore
from app.intelligence.cross_market import CrossMarketGoldContext, GoldMarketState


def _utc(value: datetime, name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware")
    return value.astimezone(timezone.utc)


@dataclass(frozen=True, slots=True, order=True)
class ReplayStream:
    """One exact provider/feed pair; instruments remain isolated inside it."""

    provider: str
    feed_id: str

    def __post_init__(self) -> None:
        if not self.provider.strip() or not self.feed_id.strip():
            raise ValueError("provider and feed_id are required")


@dataclass(frozen=True, slots=True)
class SourceClockDiagnostics:
    provider: str
    feed_id: str
    observation_count: int
    min_receive_minus_source_ms: float
    median_receive_minus_source_ms: float
    max_receive_minus_source_ms: float


@dataclass(frozen=True, slots=True)
class CrossMarketReplayResult:
    states: tuple[GoldMarketState, ...]
    eligible_event_ids: tuple[int, ...]
    excluded_future_event_ids: tuple[int, ...]
    excluded_late_event_ids: tuple[int, ...]
    scanned_high_watermarks: tuple[tuple[ReplayStream, int], ...]
    source_clock_diagnostics: tuple[SourceClockDiagnostics, ...]


class ReplayIntegrityError(RuntimeError):
    """Raised when an archive cannot be replayed without ambiguous chronology."""


class CrossMarketArchiveReplayer:
    """Rebuild cross-market context for one historical XAUUSD decision.

    This is intentionally an offline replay primitive. It sends no orders and
    never treats source/receive timestamp deltas as measured network latency.
    The archive event IDs are stable scan cursors; replay reads the complete
    selected stream history so late-arriving older events remain visible.
    """

    def __init__(self, store: CrossMarketEventStore, *, verify_payloads: bool = True) -> None:
        self.store = store
        self.verify_payloads = verify_payloads

    def replay(
        self,
        streams: Iterable[ReplayStream],
        *,
        event_time: datetime,
        availability_time: datetime,
        lookback: timedelta = timedelta(minutes=5),
        max_source_age: timedelta = timedelta(seconds=3),
        max_receive_age: timedelta = timedelta(seconds=3),
        min_observations: int = 2,
        max_streams: int = 32,
        max_observations_per_stream: int = 20_000,
    ) -> CrossMarketReplayResult:
        event_time = _utc(event_time, "event_time")
        availability_time = _utc(availability_time, "availability_time")
        if availability_time < event_time:
            # These clocks are independent; this is unusual but valid for
            # providers with clock skew. Do not silently rewrite either one.
            pass
        selected = tuple(sorted(set(streams)))
        if not selected:
            raise ValueError("at least one replay stream is required")

        scanned = []
        eligible = []
        future_ids = []
        late_ids = []
        high_watermarks = []
        for stream in selected:
            last_id = 0
            for stored in self.store.iter_events_after_id(
                stream.provider, stream.feed_id, event_id=0
            ):
                last_id = max(last_id, stored.event_id)
                scanned.append(stored)
                if self.verify_payloads and not self.store.verify_event(stored.event_id):
                    raise ReplayIntegrityError(
                        f"archived payload hash mismatch for event {stored.event_id}"
                    )
                observation = stored.observation
                if observation.source_timestamp > event_time:
                    future_ids.append(stored.event_id)
                elif observation.received_at > availability_time:
                    late_ids.append(stored.event_id)
                else:
                    eligible.append(stored)
            high_watermarks.append((stream, last_id))

        # Archive append order may contain late/out-of-order arrivals. Sort
        # only after the two causal cutoffs have been applied. A repeated
        # source timestamp in one exact stream is ambiguous and fails closed.
        eligible.sort(key=lambda item: (
            item.observation.stream_key,
            item.observation.source_timestamp,
            item.observation.received_at,
            item.event_id,
        ))
        context = CrossMarketGoldContext(
            max_streams=max_streams,
            max_observations_per_stream=max_observations_per_stream,
        )
        previous_by_stream = {}
        for stored in eligible:
            observation = stored.observation
            key = observation.stream_key
            previous = previous_by_stream.get(key)
            if previous is not None and observation.source_timestamp == previous:
                raise ReplayIntegrityError(
                    "duplicate source timestamp in stream "
                    f"{observation.provider}/{observation.feed_id}/"
                    f"{observation.instrument}/{observation.market_type}"
                )
            previous_by_stream[key] = observation.source_timestamp
            try:
                context.ingest(observation)
            except (ValueError, RuntimeError) as exc:
                raise ReplayIntegrityError(
                    f"cannot replay event {stored.event_id}: {exc}"
                ) from exc

        states = context.snapshot(
            as_of=event_time,
            received_as_of=availability_time,
            lookback=lookback,
            max_source_age=max_source_age,
            max_receive_age=max_receive_age,
            min_observations=min_observations,
        )

        offsets: dict[ReplayStream, list[float]] = {}
        for stored in eligible:
            obs = stored.observation
            key = ReplayStream(obs.provider, obs.feed_id)
            offsets.setdefault(key, []).append(
                (obs.received_at - obs.source_timestamp).total_seconds() * 1000.0
            )
        diagnostics = tuple(
            SourceClockDiagnostics(
                provider=key.provider,
                feed_id=key.feed_id,
                observation_count=len(values),
                min_receive_minus_source_ms=min(values),
                median_receive_minus_source_ms=float(median(values)),
                max_receive_minus_source_ms=max(values),
            )
            for key, values in sorted(offsets.items())
        )
        return CrossMarketReplayResult(
            states=states,
            eligible_event_ids=tuple(item.event_id for item in eligible),
            excluded_future_event_ids=tuple(sorted(future_ids)),
            excluded_late_event_ids=tuple(sorted(late_ids)),
            scanned_high_watermarks=tuple(high_watermarks),
            source_clock_diagnostics=diagnostics,
        )
