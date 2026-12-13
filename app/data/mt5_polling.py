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
from time import perf_counter_ns

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.data.mt5_checkpoint import MT5CheckpointStore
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
    poll_gap: timedelta | None = None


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

        def parse_time(value, *, field):
            if not isinstance(value, str):
                raise ValueError(f"checkpoint {field} must be an ISO timestamp")
            try:
                parsed = datetime.fromisoformat(value)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"checkpoint {field} is invalid") from exc
            if parsed.tzinfo is None or parsed.utcoffset() is None:
                raise ValueError("checkpoint timestamps must be timezone-aware")
            return parsed.astimezone(timezone.utc)

        last_end_raw = state.get("last_poll_end")
        latest_raw = state.get("latest_source_timestamp")
        last_end = parse_time(last_end_raw, field="last_poll_end") if last_end_raw is not None else None
        latest = parse_time(latest_raw, field="latest_source_timestamp") if latest_raw is not None else None
        if (last_end is None) != (latest is None) and last_end is None:
            raise ValueError("checkpoint latest timestamp requires a successful poll cursor")

        raw_counts = state.get("emitted_counts")
        if not isinstance(raw_counts, list):
            raise ValueError("checkpoint fingerprints must be a list")
        counts = Counter()
        for item in raw_counts:
            if not isinstance(item, list) or len(item) != 4:
                raise ValueError("invalid checkpoint fingerprint entry")
            timestamp, bid_raw, ask_raw, count = item
            if not isinstance(count, int) or isinstance(count, bool) or count < 1:
                raise ValueError("invalid checkpoint fingerprint count")
            fingerprint_time = parse_time(timestamp, field="fingerprint timestamp")
            try:
                bid, ask = Decimal(bid_raw), Decimal(ask_raw)
            except Exception as exc:
                raise ValueError("invalid checkpoint fingerprint prices") from exc
            if not bid.is_finite() or not ask.is_finite() or bid <= 0 or ask <= 0 or ask < bid:
                raise ValueError("checkpoint fingerprint prices must be finite positive bid/ask")
            if fingerprint_time < self.start or (last_end is not None and fingerprint_time > last_end):
                raise ValueError("checkpoint fingerprint timestamp is outside collected range")
            fingerprint = (fingerprint_time, bid, ask)
            if fingerprint in counts:
                raise ValueError("duplicate checkpoint fingerprint entry")
            counts[fingerprint] = count

        raw = state.get("totals")
        if not isinstance(raw, dict):
            raise ValueError("checkpoint totals are missing")
        try:
            gap_us = raw.get("largest_observed_tick_gap_microseconds")
            if gap_us is not None and (
                not isinstance(gap_us, int) or isinstance(gap_us, bool) or gap_us < 0
            ):
                raise ValueError("invalid checkpoint tick-gap duration")
            totals = MT5CollectionTotals(
                successful_polls=raw["successful_polls"], fetched_count=raw["fetched_count"],
                emitted_count=raw["emitted_count"], overlap_suppressed_count=raw["overlap_suppressed_count"],
                total_query_duration_ns=raw["total_query_duration_ns"], max_query_duration_ns=raw["max_query_duration_ns"],
                largest_observed_tick_gap=timedelta(microseconds=gap_us) if gap_us is not None else None,
                failed_polls=raw["failed_polls"], last_failure_type=raw.get("last_failure_type"),
                last_failure_message=raw.get("last_failure_message"),
            )
        except (KeyError, TypeError, OverflowError) as exc:
            raise ValueError("checkpoint totals are incomplete or malformed") from exc
        counters = (totals.successful_polls, totals.fetched_count, totals.emitted_count,
                    totals.overlap_suppressed_count, totals.total_query_duration_ns,
                    totals.max_query_duration_ns, totals.failed_polls)
        if any(not isinstance(v, int) or isinstance(v, bool) or v < 0 for v in counters):
            raise ValueError("checkpoint totals contain invalid counters")
        if totals.fetched_count != totals.emitted_count + totals.overlap_suppressed_count:
            raise ValueError("checkpoint fetched/emitted counters are inconsistent")
        if totals.max_query_duration_ns > totals.total_query_duration_ns:
            raise ValueError("checkpoint maximum duration exceeds total duration")
        if (totals.successful_polls == 0) != (last_end is None):
            raise ValueError("checkpoint poll count and cursor are inconsistent")
        if totals.failed_polls == 0 and (
            totals.last_failure_type is not None or totals.last_failure_message is not None
        ):
            raise ValueError("checkpoint failure metadata has no failed poll")
        if totals.failed_polls > 0 and not totals.last_failure_type:
            raise ValueError("checkpoint failed-poll count requires failure metadata")
        if any(v is not None and v < self.start for v in (last_end, latest)):
            raise ValueError("checkpoint cursor precedes collector start")
        if latest is not None and (last_end is None or latest > last_end):
            raise ValueError("checkpoint latest source timestamp exceeds poll cursor")
        self._last_poll_end = last_end
        self._latest_source_timestamp = latest
        self._emitted_counts = counts
        self._totals = totals

    def rollback_to_checkpoint(self, state: dict) -> None:
        """Restore a previously exported state after an uncommitted downstream handoff."""
        self._last_poll_end = None
        self._latest_source_timestamp = None
        self._emitted_counts = Counter()
        self._last_metrics = None
        self._totals = MT5CollectionTotals()
        self.restore_checkpoint(state)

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

    def _read_complete_history(
        self,
        start: datetime,
        end: datetime,
        *,
        depth: int = 0,
    ) -> tuple[NormalizedQuote, ...]:
        """Read a complete interval, splitting potentially capped MT5 batches.

        Splits are on millisecond boundaries with disjoint inclusive ranges.
        If the interval cannot be split further, fail closed rather than advance
        the collector cursor with potentially truncated history.
        """
        if depth > 24:
            raise RuntimeError("MT5 history range exceeded safe split depth")
        try:
            rows = self.source.read_history(start, end, max_ticks=self.max_ticks)
        except RuntimeError as exc:
            if "exceeding max_ticks=" not in str(exc):
                raise
            rows = None

        if rows is not None and len(rows) < self.max_ticks:
            return rows

        span_ms = int((end - start).total_seconds() * 1000)
        midpoint_offset_ms = span_ms // 2
        if midpoint_offset_ms < 1 or midpoint_offset_ms >= span_ms:
            raise RuntimeError(
                "MT5 history batch reached max_ticks and the interval cannot be safely split at millisecond precision"
            )
        midpoint = start + timedelta(milliseconds=midpoint_offset_ms)
        left_end = midpoint - timedelta(milliseconds=1)
        if left_end <= start or midpoint >= end:
            raise RuntimeError("MT5 history interval cannot be safely partitioned")

        left = self._read_complete_history(start, left_end, depth=depth + 1)
        right = self._read_complete_history(midpoint, end, depth=depth + 1)
        # Disjoint millisecond boundaries preserve order without duplicating
        # inclusive split-boundary ticks.
        return left + right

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

        previous_poll_end = self._last_poll_end
        poll_gap = end_utc - previous_poll_end if previous_poll_end is not None else None

        started = self.monotonic_ns()
        try:
            rows = self._read_complete_history(query_start, end_utc)
            duration = self.monotonic_ns() - started
            if duration < 0:
                raise RuntimeError("monotonic clock moved backwards")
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

        # Include the previous poll's newest source timestamp so a gap that
        # crosses a polling boundary is not silently omitted. This remains an
        # observation-gap diagnostic, not proof of missing market events.
        distinct_times = sorted({row.source_timestamp for row in rows})
        gap_times = list(distinct_times)
        previous_latest = self._latest_source_timestamp
        if previous_latest is not None and (
            not gap_times or previous_latest not in gap_times
        ):
            gap_times.append(previous_latest)
            gap_times.sort()
        largest_gap = (
            max(right - left for left, right in zip(gap_times, gap_times[1:]))
            if len(gap_times) > 1 else None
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
            poll_gap=poll_gap,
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
