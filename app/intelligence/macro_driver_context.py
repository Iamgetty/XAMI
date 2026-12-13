"""Causal, rights-gated macro/related-market context for XAUUSD.

Driver series retain their own units and identities. This module deliberately
does not combine unlike levels into a synthetic gold price or trade signal.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Literal


DriverKind = Literal["dxy", "us10y_nominal_yield", "us10y_real_yield", "silver"]
DriverUnit = Literal["index_points", "percent", "usd_per_oz"]
RightsStatus = Literal["research_approved", "commercial_approved"]


def _utc(value: datetime, name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware")
    return value.astimezone(timezone.utc)


def _decimal(value: Decimal | str | int | float, name: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{name} must be a finite decimal") from exc
    if not result.is_finite():
        raise ValueError(f"{name} must be a finite decimal")
    return result


@dataclass(frozen=True, slots=True)
class MacroDriverObservation:
    provider: str
    feed_id: str
    instrument: str
    driver_kind: DriverKind
    source_timestamp: datetime
    received_at: datetime
    value: Decimal | str | int | float
    unit: DriverUnit
    rights_status: RightsStatus
    rights_evidence_ref: str

    def __post_init__(self) -> None:
        for value, name in (
            (self.provider, "provider"), (self.feed_id, "feed_id"),
            (self.instrument, "instrument"), (self.rights_evidence_ref, "rights_evidence_ref"),
        ):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} is required")
        expected_units = {
            "dxy": "index_points",
            "us10y_nominal_yield": "percent",
            "us10y_real_yield": "percent",
            "silver": "usd_per_oz",
        }
        if self.driver_kind not in expected_units:
            raise ValueError("unsupported driver_kind")
        if self.unit != expected_units[self.driver_kind]:
            raise ValueError("driver unit does not match driver_kind")
        if self.rights_status not in ("research_approved", "commercial_approved"):
            raise PermissionError("macro context requires approved data rights")
        object.__setattr__(self, "source_timestamp", _utc(self.source_timestamp, "source_timestamp"))
        object.__setattr__(self, "received_at", _utc(self.received_at, "received_at"))
        number = _decimal(self.value, "value")
        if self.driver_kind in ("dxy", "silver") and number <= 0:
            raise ValueError("index and silver values must be greater than zero")
        object.__setattr__(self, "value", number)

    @property
    def stream_key(self) -> tuple[str, str, str, str]:
        return self.provider, self.feed_id, self.instrument, self.driver_kind


@dataclass(frozen=True, slots=True)
class MacroDriverFeature:
    provider: str
    feed_id: str
    instrument: str
    driver_kind: DriverKind
    unit: DriverUnit
    status: Literal["READY", "STALE", "WARMING_UP", "NO_DATA"]
    latest_value: float | None
    change: float | None
    change_unit: Literal["basis_points", "percent"] | None
    source_age_seconds: float | None
    receive_age_seconds: float | None
    observation_count: int
    source_event_timestamps: tuple[datetime, ...]


@dataclass(frozen=True, slots=True)
class MacroDriverSnapshot:
    event_time: datetime
    availability_time: datetime
    features: tuple[MacroDriverFeature, ...]
    diagnostic_only: Literal[True] = True


class MacroDriverContext:
    """Bounded independent driver streams with event/availability-time cutoffs."""

    def __init__(self, *, max_streams: int = 24, max_observations_per_stream: int = 10_000) -> None:
        if isinstance(max_streams, bool) or not isinstance(max_streams, int) or max_streams < 1:
            raise ValueError("max_streams must be a positive integer")
        if isinstance(max_observations_per_stream, bool) or not isinstance(max_observations_per_stream, int) or max_observations_per_stream < 2:
            raise ValueError("max_observations_per_stream must be at least two")
        self.max_streams = max_streams
        self.max_observations_per_stream = max_observations_per_stream
        self._streams: dict[tuple[str, str, str, str], list[MacroDriverObservation]] = {}

    def ingest(self, observation: MacroDriverObservation) -> None:
        if not isinstance(observation, MacroDriverObservation):
            raise TypeError("observation must be a MacroDriverObservation")
        key = observation.stream_key
        stream = self._streams.get(key)
        if stream is None:
            if len(self._streams) >= self.max_streams:
                raise RuntimeError("macro driver stream capacity reached")
            stream = []
            self._streams[key] = stream
        if stream and observation.source_timestamp <= stream[-1].source_timestamp:
            raise ValueError("each macro driver stream must be strictly chronological")
        stream.append(observation)
        if len(stream) > self.max_observations_per_stream:
            del stream[:len(stream) - self.max_observations_per_stream]

    def snapshot(
        self,
        *,
        event_time: datetime,
        availability_time: datetime,
        lookback: timedelta = timedelta(minutes=15),
        max_source_age: timedelta = timedelta(minutes=5),
        max_receive_age: timedelta = timedelta(minutes=5),
        min_observations: int = 2,
    ) -> MacroDriverSnapshot:
        event_time = _utc(event_time, "event_time")
        availability_time = _utc(availability_time, "availability_time")
        if availability_time < event_time:
            raise ValueError("availability_time cannot precede event_time")
        if lookback <= timedelta(0) or max_source_age <= timedelta(0) or max_receive_age <= timedelta(0):
            raise ValueError("lookback and freshness limits must be positive")
        if isinstance(min_observations, bool) or not isinstance(min_observations, int) or min_observations < 2:
            raise ValueError("min_observations must be at least two")

        features = []
        for key, stream in sorted(self._streams.items()):
            provider, feed_id, instrument, driver_kind = key
            eligible = [item for item in stream
                        if item.source_timestamp <= event_time and item.received_at <= availability_time]
            if not eligible:
                latest = stream[-1]
                features.append(MacroDriverFeature(
                    provider, feed_id, instrument, driver_kind, latest.unit, "NO_DATA",
                    None, None, None, None, None, 0, (),
                ))
                continue

            latest = eligible[-1]
            source_age = event_time - latest.source_timestamp
            receive_age = availability_time - latest.received_at
            window_start = event_time - lookback
            window = [item for item in eligible if item.source_timestamp >= window_start]
            status = "READY"
            change = None
            change_unit = None
            if source_age > max_source_age or receive_age > max_receive_age:
                status = "STALE"
            elif len(window) < min_observations:
                status = "WARMING_UP"
            else:
                baseline = window[0].value
                if driver_kind in ("us10y_nominal_yield", "us10y_real_yield"):
                    change = float((latest.value - baseline) * Decimal("100"))
                    change_unit = "basis_points"
                else:
                    change = float((latest.value / baseline - Decimal("1")) * Decimal("100"))
                    change_unit = "percent"
            features.append(MacroDriverFeature(
                provider, feed_id, instrument, driver_kind, latest.unit, status,
                float(latest.value), change, change_unit, source_age.total_seconds(),
                receive_age.total_seconds(), len(window),
                tuple(item.source_timestamp for item in window),
            ))
        return MacroDriverSnapshot(event_time, availability_time, tuple(features))
