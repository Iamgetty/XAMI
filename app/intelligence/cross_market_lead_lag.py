"""Causal pairwise lead/lag return diagnostics for archived gold streams.

Correlations are descriptive, not causal or predictive. Only dimensionless
returns are compared; absolute prices and unlike quote units are never mixed.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from math import sqrt
from typing import Iterable

from app.intelligence.cross_market import GoldMarketObservation


@dataclass(frozen=True, slots=True)
class LeadLagPair:
    leader: tuple[str, str, str, str, str | None]
    follower: tuple[str, str, str, str, str | None]
    lag: timedelta
    status: str
    sample_count: int
    correlation: float | None
    mean_leader_return_bps: float | None
    mean_follower_return_bps: float | None


@dataclass(frozen=True, slots=True)
class CrossMarketLeadLagSnapshot:
    event_time: datetime
    availability_time: datetime
    pairs: tuple[LeadLagPair, ...]
    diagnostic_only: bool = True


class CrossMarketLeadLagAnalyzer:
    """Compare return intervals at explicit timestamp lags with bounded skew."""

    VERSION = "cross-market-lead-lag-v1"

    def __init__(self, *, max_streams: int = 32, max_observations_per_stream: int = 20_000,
                 max_pairs: int = 256):
        for name, value in (("max_streams", max_streams),
                            ("max_observations_per_stream", max_observations_per_stream),
                            ("max_pairs", max_pairs)):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        self.max_streams = max_streams
        self.max_observations_per_stream = max_observations_per_stream
        self.max_pairs = max_pairs

    def analyze(self, observations: Iterable[GoldMarketObservation], *,
                event_time: datetime, availability_time: datetime,
                lags: tuple[timedelta, ...] = (timedelta(0), timedelta(seconds=1),
                                               timedelta(seconds=5)),
                max_timestamp_skew: timedelta = timedelta(milliseconds=250),
                min_samples: int = 20,
                max_interval_gap: timedelta | None = None) -> CrossMarketLeadLagSnapshot:
        for value, name in ((event_time, "event_time"), (availability_time, "availability_time")):
            if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
                raise ValueError(f"{name} must be timezone-aware")
        if max_timestamp_skew < timedelta(0):
            raise ValueError("max_timestamp_skew cannot be negative")
        if max_interval_gap is not None and max_interval_gap <= timedelta(0):
            raise ValueError("max_interval_gap must be positive")
        if isinstance(min_samples, bool) or not isinstance(min_samples, int) or min_samples < 3:
            raise ValueError("min_samples must be an integer of at least three")
        if not lags or any(not isinstance(lag, timedelta) or lag < timedelta(0) for lag in lags):
            raise ValueError("lags must be non-empty, non-negative timedeltas")
        if len(set(lags)) != len(lags):
            raise ValueError("lags must be unique")

        groups = {}
        for row in observations:
            if row.source_timestamp > event_time or row.received_at > availability_time:
                raise ValueError("lead/lag input contains an observation beyond causal cutoffs")
            groups.setdefault(row.stream_key, []).append(row)
        if len(groups) > self.max_streams:
            raise ValueError("lead/lag stream count exceeds configured capacity")

        returns = {}
        metadata = {}
        for key, rows in sorted(groups.items()):
            if len(rows) > self.max_observations_per_stream:
                raise ValueError("lead/lag observation count exceeds configured capacity")
            rows = sorted(rows, key=lambda row: row.source_timestamp)
            if any(a.source_timestamp == b.source_timestamp for a, b in zip(rows, rows[1:])):
                raise ValueError("duplicate source timestamp in lead/lag stream")
            metadata[key] = (rows[0].currency, rows[0].quote_unit)
            values = []
            for a, b in zip(rows, rows[1:]):
                gap = b.source_timestamp - a.source_timestamp
                if max_interval_gap is not None and gap > max_interval_gap:
                    continue
                values.append((b.source_timestamp, 10_000.0 * __import__("math").log(
                    float(b.midpoint / a.midpoint))))
            returns[key] = values

        keys = sorted(groups)
        # A positive lag is directional: test both possible leaders. A zero
        # lag is simultaneous and is emitted once in stable stream-key order.
        directional_lag_count = sum(1 if lag == timedelta(0) else 2 for lag in lags)
        pair_count = len(keys) * (len(keys) - 1) // 2
        if pair_count * directional_lag_count > self.max_pairs:
            raise ValueError("lead/lag pair count exceeds configured capacity")

        def compare(leader, follower, lag):
            leader_returns = returns[leader]
            follower_returns = returns[follower]
            aligned_leader, aligned_follower = [], []
            used = set()
            for timestamp, value in leader_returns:
                target = timestamp + lag
                candidates = [
                    (abs((other_time - target).total_seconds()), idx, other_value)
                    for idx, (other_time, other_value) in enumerate(follower_returns)
                    if idx not in used and abs(other_time - target) <= max_timestamp_skew
                ]
                if not candidates:
                    continue
                _, idx, other_value = min(candidates, key=lambda item: (item[0], item[1]))
                used.add(idx)
                aligned_leader.append(value)
                aligned_follower.append(other_value)
            n = len(aligned_leader)
            corr = mean_leader = mean_follower = None
            status = "INSUFFICIENT_SAMPLES"
            if n >= min_samples:
                mean_leader = sum(aligned_leader) / n
                mean_follower = sum(aligned_follower) / n
                variance_leader = sum((x - mean_leader) ** 2 for x in aligned_leader)
                variance_follower = sum((x - mean_follower) ** 2 for x in aligned_follower)
                if variance_leader > 0 and variance_follower > 0:
                    corr = sum(
                        (x - mean_leader) * (y - mean_follower)
                        for x, y in zip(aligned_leader, aligned_follower)
                    ) / sqrt(variance_leader * variance_follower)
                    status = "READY"
                else:
                    status = "ZERO_VARIANCE"
            return LeadLagPair(
                leader, follower, lag, status, n, corr, mean_leader, mean_follower
            )

        output = []
        for i, left in enumerate(keys):
            for right in keys[i + 1:]:
                # Compare percentage returns only. Currency and quote units are
                # retained in identity; mismatched denominations fail closed.
                if metadata[left] != metadata[right]:
                    continue
                for lag in lags:
                    output.append(compare(left, right, lag))
                    if lag > timedelta(0):
                        output.append(compare(right, left, lag))
        return CrossMarketLeadLagSnapshot(event_time, availability_time, tuple(output))
