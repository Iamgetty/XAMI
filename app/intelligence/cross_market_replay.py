"""Deterministic, causal replay of archived cross-market gold observations.

Archive order is append order, not market chronology. Replay therefore selects
events using both event time and availability time, verifies original payloads,
then orders eligible observations independently within each exact source stream.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from statistics import median
from typing import Callable, Iterable

from app.data.cross_market_event_store import CrossMarketEventStore
from app.intelligence.cross_market import CrossMarketGoldContext, GoldMarketObservation, GoldMarketState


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
    source_timestamp_regressions_in_archive_order: int
    receive_timestamp_regressions_in_archive_order: int
    clock_reference_status: str


@dataclass(frozen=True, slots=True)
class ContinuityGap:
    provider: str
    feed_id: str
    instrument: str
    market_type: str
    contract_month: str | None
    session_id: str
    previous_event_id: int
    next_event_id: int
    gap: timedelta

@dataclass(frozen=True, slots=True)
class ReplayStateLineage:
    provider: str
    feed_id: str
    instrument: str
    market_type: str
    contract_month: str | None
    event_ids: tuple[int, ...]
    first_event_at: datetime | None
    last_event_at: datetime | None
    first_mid: Decimal | None
    last_mid: Decimal | None

@dataclass(frozen=True, slots=True)
class CrossMarketReplayResult:
    event_time: datetime
    availability_time: datetime
    lookback: timedelta
    states: tuple[GoldMarketState, ...]
    eligible_event_ids: tuple[int, ...]
    excluded_future_event_ids: tuple[int, ...]
    excluded_late_event_ids: tuple[int, ...]
    scanned_high_watermarks: tuple[tuple[ReplayStream, int], ...]
    source_clock_diagnostics: tuple[SourceClockDiagnostics, ...]
    continuity_gaps: tuple[ContinuityGap, ...]
    state_lineage: tuple[ReplayStateLineage, ...]
    eligible_observations: tuple[GoldMarketObservation, ...] = ()


class ReplayIntegrityError(RuntimeError):
    """Raised when an archive cannot be replayed without ambiguous chronology."""


class CrossMarketArchiveReplayer:
    """Rebuild cross-market context for one historical XAUUSD decision.

    This is intentionally an offline replay primitive. It sends no orders and
    never treats source/receive timestamp deltas as measured network latency.
    Replay queries only the source-time window that can affect this decision.
    Late arrivals within that window remain visible, while the archive high
    watermark is read independently without scanning older history.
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
        session_key: Callable[[GoldMarketObservation], str] | None = None,
        max_inter_event_gap: timedelta | None = None,
    ) -> CrossMarketReplayResult:
        event_time = _utc(event_time, "event_time")
        availability_time = _utc(availability_time, "availability_time")
        if (session_key is None) != (max_inter_event_gap is None):
            raise ValueError('session_key and max_inter_event_gap must be provided together')
        if max_inter_event_gap is not None and max_inter_event_gap <= timedelta(0):
            raise ValueError('max_inter_event_gap must be positive')
        selected = tuple(sorted(set(streams)))
        if not selected:
            raise ValueError("at least one replay stream is required")

        eligible = []
        future_ids = []
        late_ids = []
        high_watermarks = []
        clock_offsets: dict[ReplayStream, list[float]] = {}
        clock_anomalies: dict[ReplayStream, list[int]] = {}
        previous_archive_times = {}
        scanned_counts = {}
        window_start = event_time - lookback - max_source_age
        future_window_end = event_time + max_source_age
        for stream in selected:
            last_id = self.store.stream_high_watermark(stream.provider, stream.feed_id)
            for stored in self.store.iter_events_in_source_window(
                stream.provider, stream.feed_id,
                start=window_start, end=future_window_end, max_event_id=last_id,
            ):
                if self.verify_payloads and not self.store.verify_event(stored.event_id):
                    raise ReplayIntegrityError(
                        f"archived payload hash mismatch for event {stored.event_id}"
                    )
                observation = stored.observation
                source_key = observation.stream_key
                clock_key = ReplayStream(observation.provider, observation.feed_id)
                previous_times = previous_archive_times.get(source_key)
                anomaly_counts = clock_anomalies.setdefault(clock_key, [0, 0])
                if previous_times is not None:
                    if observation.source_timestamp <= previous_times[0]:
                        anomaly_counts[0] += 1
                    if observation.received_at < previous_times[1]:
                        anomaly_counts[1] += 1
                previous_archive_times[source_key] = (observation.source_timestamp, observation.received_at)
                clock_offsets.setdefault(clock_key, []).append(
                    (observation.received_at - observation.source_timestamp).total_seconds() * 1000.0
                )
                scanned_counts[source_key] = scanned_counts.get(source_key, 0) + 1
                if scanned_counts[source_key] > max_observations_per_stream:
                    raise ReplayIntegrityError('per-stream replay observation capacity exceeded')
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

        state_lineage = []
        for state in states:
            key = (state.provider, state.feed_id, state.instrument, state.market_type, state.contract_month)
            if state.observed_at is None:
                matching = ()
            else:
                window_start = state.observed_at - lookback
                matching = tuple(
                    stored for stored in eligible
                    if stored.observation.stream_key == key
                    and window_start <= stored.observation.source_timestamp <= state.observed_at
                    and stored.observation.received_at <= availability_time
                )
                if len(matching) != state.observation_count:
                    raise ReplayIntegrityError('replay state lineage does not match its observation count')
            first = matching[0] if matching else None
            last = matching[-1] if matching else None
            state_lineage.append(ReplayStateLineage(
                provider=state.provider, feed_id=state.feed_id, instrument=state.instrument,
                market_type=state.market_type, contract_month=state.contract_month,
                event_ids=tuple(item.event_id for item in matching),
                first_event_at=first.observation.source_timestamp if first else None,
                last_event_at=last.observation.source_timestamp if last else None,
                first_mid=first.observation.midpoint if first else None,
                last_mid=last.observation.midpoint if last else None,
            ))

        continuity_gaps = []
        if session_key is not None and max_inter_event_gap is not None:
            by_stream = {}
            for stored in eligible:
                by_stream.setdefault(stored.observation.stream_key, []).append(stored)
            for key, events in sorted(by_stream.items()):
                previous = None
                previous_session = None
                for stored in events:
                    try:
                        current_session = session_key(stored.observation)
                    except Exception as exc:
                        raise ReplayIntegrityError('session calendar failed during replay') from exc
                    if not isinstance(current_session, str) or not current_session.strip():
                        raise ReplayIntegrityError('session calendar must return a non-empty session ID')
                    if previous is not None and current_session == previous_session:
                        gap = stored.observation.source_timestamp - previous.observation.source_timestamp
                        if gap > max_inter_event_gap:
                            continuity_gaps.append(ContinuityGap(
                                provider=key[0], feed_id=key[1], instrument=key[2],
                                market_type=key[3], contract_month=key[4],
                                session_id=current_session,
                                previous_event_id=previous.event_id,
                                next_event_id=stored.event_id, gap=gap,
                            ))
                    previous = stored
                    previous_session = current_session

        offsets = clock_offsets
        diagnostics = tuple(
            SourceClockDiagnostics(
                provider=key.provider,
                feed_id=key.feed_id,
                observation_count=len(values),
                min_receive_minus_source_ms=min(values),
                median_receive_minus_source_ms=float(median(values)),
                max_receive_minus_source_ms=max(values),
                source_timestamp_regressions_in_archive_order=clock_anomalies.get(key, [0, 0])[0],
                receive_timestamp_regressions_in_archive_order=clock_anomalies.get(key, [0, 0])[1],
                clock_reference_status='NOT_CALIBRATED',
            )
            for key, values in sorted(offsets.items())
        )
        return CrossMarketReplayResult(
            event_time=event_time, availability_time=availability_time, lookback=lookback,
            states=states,
            eligible_event_ids=tuple(item.event_id for item in eligible),
            excluded_future_event_ids=tuple(sorted(future_ids)),
            excluded_late_event_ids=tuple(sorted(late_ids)),
            scanned_high_watermarks=tuple(high_watermarks),
            source_clock_diagnostics=diagnostics,
            continuity_gaps=tuple(continuity_gaps),
            state_lineage=tuple(state_lineage),
            eligible_observations=tuple(item.observation for item in eligible),
        )
