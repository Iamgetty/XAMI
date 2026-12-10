"""Incremental, read-only MT5 historical-tick polling with bounded overlap.

This is polling, not a lossless event-stream guarantee. It uses COPY_TICKS_ALL
range queries and count-based overlap suppression. Exact duplicate events with
the same millisecond timestamp and bid/ask remain observationally ambiguous.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from time import perf_counter_ns\n\nfrom typing import TYPE_CHECKING\n\nif TYPE_CHECKING:\n    from app.data.mt5_checkpoint import MT5CheckpointStore
from typing import Callable

from app.data.mt5_readonly import MT5ReadOnlyQuoteSource
from app.data.quote_contract import NormalizedQuote


Fingerprint = tuple[datetime, Decimal, Decimal]


@dataclass(frozen=True, slots=True)
class MTPollMetrics:
    query_start: datetime
    query_end: datetime
    query_duration_ns: int
    fetched_count: int
    emitted_count: int
    overlap_suppressed_count: int
    max_ticks_reached: bool
    largest_observed_tick_gap: timedelta | None


@dataclass(frozen=True, slots=True)
class MT5CollectionTotals:
    successful_polls: int = 0
    fetched_count: int = 0
    emitted_count: int = 0
    overlap_suppressed_count: int = 0
    total_query_duration_ns: int = 0
    max_query_duration_ns: int = 0
    largest_observed_tick_gap: timedelta | None = None
    failed_polls: int = 0
    last_failure_type: str | None = None
    last_failure_message: str | None = None


class MT5IncrementalTickCollector:
    """Collect newly observed ticks from a running MT5 terminal.

    The caller controls polling cadence by calling poll_once(end=...). The
    overlap window is a configurable maximum-lateness recovery horizon.
    """

    def __init__(
        self,
        source: MT5ReadOnlyQuoteSource,
        *,
        start: datetime,
        overlap: timedelta = timedelta(seconds=5),
        max_ticks: int = 100_000,
        monotonic_ns: Callable[[], int] = perf_counter_ns,
    ) -> None:
        if start.tzinfo is None or start.utcoffset() is None:
            raise ValueError("start must be timezone-aware")
        if overlap <= timedelta(0):
            raise ValueError("overlap must be greater than zero")
        if not isinstance(max_ticks, int) or isinstance(max_ticks, bool) or max_ticks < 1:
            raise ValueError("max_ticks must be a positive integer")
        self.source = source
        self.start = start.astimezone(timezone.utc)
        self.overlap = overlap
        self.max_ticks = max_ticks
        self.monotonic_ns = monotonic_ns
        self._last_poll_end: datetime | None = None
        self._latest_source_timestamp: datetime | None = None
        self._emitted_counts: Counter[Fingerprint] = Counter()
        self._last_metrics: MTPollMetrics | None = None
        self._totals = MT5CollectionTotals()

    @staticmethod
    def _fingerprint(quote: NormalizedQuote) -> Fingerprint:
        return (quote.source_timestamp, quote.bid, quote.ask)

    @property
    def latest_source_timestamp(self) -> datetime | None:
        return self._latest_source_timestamp

    @property
    def last_poll_end(self) -> datetime | None:
        return self._last_poll_end

    @property
    def last_metrics(self) -> MTPollMetrics | None:
        return self._last_metrics

    @property
    def totals(self) -> MT5CollectionTotals:
        return self._totals


    def checkpoint_state(self) -> dict:
        """Export bounded collector state for an explicit downstream commit."""
        return {
            "version": 1, "feed_id": self.source.feed_id, "symbol": self.source.symbol,
            "start": self.start.isoformat(),
            "overlap_microseconds": int(self.overlap.total_seconds() * 1_000_000),
            "max_ticks": self.max_ticks,
            "last_poll_end": self._last_poll_end.isoformat() if self._last_poll_end else None,
            "latest_source_timestamp": self._latest_source_timestamp.isoformat() if self._latest_source_timestamp else None,
            "emitted_counts": [
                [ts.isoformat(), str(bid), str(ask), count]
                for (ts, bid, ask), count in self._emitted_counts.items()
            ],
            "totals": {
                "successful_polls": self._totals.successful_polls,
                "fetched_count": self._totals.fetched_count,
                "emitted_count": self._totals.emitted_count,
                "overlap_suppressed_count": self._totals.overlap_suppressed_count,
                "total_query_duration_ns": self._totals.total_query_duration_ns,
                "max_query_duration_ns": self._totals.max_query_duration_ns,
                "largest_observed_tick_gap_microseconds": (
                    int(self._totals.largest_observed_tick_gap.total_seconds() * 1_000_000)
                    if self._totals.largest_observed_tick_gap is not None else None
                ),
                "failed_polls": self._totals.failed_polls,
                "last_failure_type": self._totals.last_failure_type,
                "last_failure_message": self._totals.last_failure_message,
            },
        }

    def restore_checkpoint(self, state: dict) -> None:
        """Restore a validated checkpoint into a fresh collector only."""
        if self._last_poll_end is not None or self._latest_source_timestamp is not None:
            raise RuntimeError("checkpoint can only be restored into a fresh collector")
        if state.get("version") != 1:
            raise ValueError("unsupported MT5 checkpoint version")
        expected = (self.source.feed_id, self.source.symbol, self.start.isoformat(),
                    int(self.overlap.total_seconds() * 1_000_000), self.max_ticks)
        actual = (state.get("feed_id"), state.get("symbol"), state.get("start"),
                  state.get("overlap_microseconds"), state.get("max_ticks"))
        if actual != expected:
            raise ValueError("MT5 checkpoint feed or collector configuration mismatch")

        def parse_time(value):
            return datetime.fromisoformat(value) if value is not None else None

        last_end = parse_time(state.get("last_poll_end"))
        latest = parse_time(state.get("latest_source_timestamp"))
        for value in (last_end, latest):
            if value is not None and (value.tzinfo is None or value.utcoffset() is None):
                raise ValueError("checkpoint timestamps must be timezone-aware")
        counts = Counter()
        for item in state.get("emitted_counts", []):
            if not isinstance(item, list) or len(item) != 4:
                raise ValueError("invalid checkpoint fingerprint entry")
            timestamp, bid, ask, count = item
            if not isinstance(count, int) or isinstance(count, bool) or count < 1:
                raise ValueError("invalid checkpoint fingerprint count")
            counts[(parse_time(timestamp), Decimal(bid), Decimal(ask))] = count
        raw = state.get("totals")
        if not isinstance(raw, dict):
            raise ValueError("checkpoint totals are missing")
        gap_us = raw.get("largest_observed_tick_gap_microseconds")
        totals = MT5CollectionTotals(
            successful_polls=raw["successful_polls"], fetched_count=raw["fetched_count"],
            emitted_count=raw["emitted_count"], overlap_suppressed_count=raw["overlap_suppressed_count"],
            total_query_duration_ns=raw["total_query_duration_ns"], max_query_duration_ns=raw["max_query_duration_ns"],
            largest_observed_tick_gap=timedelta(microseconds=gap_us) if gap_us is not None else None,
            failed_polls=raw["failed_polls"], last_failure_type=raw.get("last_failure_type"),
            last_failure_message=raw.get("last_failure_message"),
        )
        counters = (totals.successful_polls, totals.fetched_count, totals.emitted_count,
                    totals.overlap_suppressed_count, totals.total_query_duration_ns,
                    totals.max_query_duration_ns, totals.failed_polls)
        if any(not isinstance(v, int) or isinstance(v, bool) or v < 0 for v in counters):
            raise ValueError("checkpoint totals contain invalid counters")
        if any(v is not None and v < self.start for v in (last_end, latest)):
            raise ValueError("checkpoint cursor precedes collector start")
        self._last_poll_end = last_end.astimezone(timezone.utc) if last_end else None
        self._latest_source_timestamp = latest.astimezone(timezone.utc) if latest else None
        self._emitted_counts = counts
        self._totals = totals

    def save_checkpoint(self, store: "MT5CheckpointStore") -> None:
        """Persist state after downstream processing has committed."""
        store.save(feed_id=self.source.feed_id, symbol=self.source.symbol,
                   state=self.checkpoint_state())

    def load_checkpoint(self, store: "MT5CheckpointStore") -> bool:
        state = store.load(feed_id=self.source.feed_id, symbol=self.source.symbol)
        if state is None:
            return False
        self.restore_checkpoint(state)
        return True

    def poll_once(self, *, end: datetime) -> tuple[NormalizedQuote, ...]:
        """Return newly observed rows; reject a potentially truncated full batch."""
        if end.tzinfo is None or end.utcoffset() is None:
            raise ValueError("end must be timezone-aware")
        end_utc = end.astimezone(timezone.utc)
        if end_utc <= self.start:
            raise ValueError("end must be later than collector start")
        if self._last_poll_end is not None and end_utc < self._last_poll_end:
            raise ValueError("end must not move backwards between polls")

        anchor = self._latest_source_timestamp
        if self._last_poll_end is not None and (
            anchor is None or self._last_poll_end > anchor
        ):
            anchor = self._last_poll_end
        query_start = self.start if anchor is None else max(
            self.start, anchor - self.overlap
        )

        started = self.monotonic_ns()
        try:
            rows = self.source.read_history(query_start, end_utc, max_ticks=self.max_ticks)
            duration = self.monotonic_ns() - started
            if duration < 0:
                raise RuntimeError("monotonic clock moved backwards")
            if len(rows) >= self.max_ticks:
                # A full batch may have been truncated by the terminal/API. Do not
                # advance the cursor or claim coverage; retry with a smaller window.
                raise RuntimeError(
                    f"MT5 returned max_ticks={self.max_ticks}; interval may be truncated, split the range"
                )
            for quote in rows:
                if quote.source_timestamp < query_start or quote.source_timestamp > end_utc:
                    raise RuntimeError("MT5 returned a tick outside the requested polling interval")
        except Exception as exc:
            self._totals = replace(
                self._totals,
                failed_polls=self._totals.failed_polls + 1,
                last_failure_type=type(exc).__name__,
                last_failure_message=str(exc)[:500],
            )
            raise

        self._emitted_counts = Counter({
            key: count
            for key, count in self._emitted_counts.items()
            if key[0] >= query_start
        })
        prior_counts = self._emitted_counts.copy()
        batch_counts: Counter[Fingerprint] = Counter()
        newly_observed: list[NormalizedQuote] = []

        for quote in rows:
            fingerprint = self._fingerprint(quote)
            batch_counts[fingerprint] += 1
            if batch_counts[fingerprint] > prior_counts[fingerprint]:
                newly_observed.append(quote)

        for fingerprint, count in batch_counts.items():
            self._emitted_counts[fingerprint] = max(
                self._emitted_counts[fingerprint], count
            )

        largest_gap = None
        distinct_times = sorted({row.source_timestamp for row in rows})
        if len(distinct_times) > 1:
            largest_gap = max(
                right - left for left, right in zip(distinct_times, distinct_times[1:])
            )

        if rows:
            newest = max(row.source_timestamp for row in rows)
            if self._latest_source_timestamp is None or newest > self._latest_source_timestamp:
                self._latest_source_timestamp = newest
        self._last_poll_end = end_utc
        self._last_metrics = MTPollMetrics(
            query_start=query_start,
            query_end=end_utc,
            query_duration_ns=duration,
            fetched_count=len(rows),
            emitted_count=len(newly_observed),
            overlap_suppressed_count=len(rows) - len(newly_observed),
            max_ticks_reached=False,
            largest_observed_tick_gap=largest_gap,
        )
        previous_gap = self._totals.largest_observed_tick_gap
        self._totals = replace(
            self._totals,
            successful_polls=self._totals.successful_polls + 1,
            fetched_count=self._totals.fetched_count + len(rows),
            emitted_count=self._totals.emitted_count + len(newly_observed),
            overlap_suppressed_count=self._totals.overlap_suppressed_count
                + len(rows) - len(newly_observed),
            total_query_duration_ns=self._totals.total_query_duration_ns + duration,
            max_query_duration_ns=max(self._totals.max_query_duration_ns, duration),
            largest_observed_tick_gap=max(
                (gap for gap in (previous_gap, largest_gap) if gap is not None),
                default=None,
            ),
        )
        return tuple(newly_observed)
