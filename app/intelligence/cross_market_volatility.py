"""Causal, instrument-separated realized-volatility diagnostics.

The output is descriptive research metadata only. It is not annualized,
forecast volatility, a trading signal, or a comparison of absolute prices.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from math import sqrt
from statistics import median
from typing import Iterable

from app.intelligence.cross_market import GoldMarketObservation


@dataclass(frozen=True, slots=True)
class StreamVolatility:
    provider: str
    feed_id: str
    instrument: str
    market_type: str
    contract_month: str | None
    currency: str
    quote_unit: str
    status: str
    observation_count: int
    return_count: int
    window_start: datetime | None
    window_end: datetime | None
    coverage: timedelta | None
    median_interval: timedelta | None
    realized_volatility_bps: float | None
    mean_absolute_return_bps: float | None
    max_absolute_return_bps: float | None


@dataclass(frozen=True, slots=True)
class CrossMarketVolatilitySnapshot:
    event_time: datetime
    availability_time: datetime
    streams: tuple[StreamVolatility, ...]
    diagnostic_only: bool = True


class CrossMarketVolatilityAnalyzer:
    """Calculate within-stream log-return volatility from causally replayed rows."""

    VERSION = "cross-market-realized-volatility-v1"

    def __init__(self, *, max_streams: int = 64, max_observations_per_stream: int = 20_000):
        if isinstance(max_streams, bool) or not isinstance(max_streams, int) or max_streams < 1:
            raise ValueError("max_streams must be a positive integer")
        if isinstance(max_observations_per_stream, bool) or not isinstance(max_observations_per_stream, int) or max_observations_per_stream < 3:
            raise ValueError("max_observations_per_stream must be an integer of at least three")
        self.max_streams = max_streams
        self.max_observations_per_stream = max_observations_per_stream

    def analyze(
        self,
        observations: Iterable[GoldMarketObservation],
        *,
        event_time: datetime,
        availability_time: datetime,
        min_returns: int = 2,
        max_interval_gap: timedelta | None = None,
    ) -> CrossMarketVolatilitySnapshot:
        for value, name in ((event_time, "event_time"), (availability_time, "availability_time")):
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError(f"{name} must be timezone-aware")
        if isinstance(min_returns, bool) or not isinstance(min_returns, int) or min_returns < 2:
            raise ValueError("min_returns must be an integer of at least two")
        if max_interval_gap is not None and max_interval_gap <= timedelta(0):
            raise ValueError("max_interval_gap must be positive")

        groups = {}
        for item in observations:
            if item.source_timestamp > event_time or item.received_at > availability_time:
                raise ValueError("volatility input contains an observation beyond causal cutoffs")
            groups.setdefault(item.stream_key, []).append(item)
        if len(groups) > self.max_streams:
            raise ValueError("volatility stream count exceeds configured capacity")

        results = []
        for key, rows in sorted(groups.items()):
            if len(rows) > self.max_observations_per_stream:
                raise ValueError("volatility observation count exceeds configured capacity")
            rows = sorted(rows, key=lambda row: (row.source_timestamp, row.received_at))
            if any(a.source_timestamp == b.source_timestamp for a, b in zip(rows, rows[1:])):
                raise ValueError("duplicate source timestamp in volatility stream")
            intervals = [
                (b.source_timestamp - a.source_timestamp).total_seconds()
                for a, b in zip(rows, rows[1:])
            ]
            returns = []
            for a, b, interval in zip(rows, rows[1:], intervals):
                if max_interval_gap is not None and timedelta(seconds=interval) > max_interval_gap:
                    continue
                returns.append(10_000.0 * __import__("math").log(float(b.midpoint / a.midpoint)))
            coverage = rows[-1].source_timestamp - rows[0].source_timestamp
            if len(returns) < min_returns:
                status = "INSUFFICIENT_OBSERVATIONS"
                rv = mean_abs = max_abs = None
            else:
                status = "READY"
                rv = sqrt(sum(value * value for value in returns))
                mean_abs = sum(abs(value) for value in returns) / len(returns)
                max_abs = max(abs(value) for value in returns)
            results.append(StreamVolatility(
                provider=key[0], feed_id=key[1], instrument=key[2],
                market_type=key[3], contract_month=key[4],
                currency=rows[-1].currency, quote_unit=rows[-1].quote_unit,
                status=status, observation_count=len(rows), return_count=len(returns),
                window_start=rows[0].source_timestamp, window_end=rows[-1].source_timestamp,
                coverage=coverage,
                median_interval=timedelta(seconds=median(intervals)) if intervals else None,
                realized_volatility_bps=rv, mean_absolute_return_bps=mean_abs,
                max_absolute_return_bps=max_abs,
            ))
        return CrossMarketVolatilitySnapshot(
            event_time=event_time, availability_time=availability_time,
            streams=tuple(results),
        )
