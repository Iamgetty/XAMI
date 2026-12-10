"""Incremental, read-only MT5 historical-tick polling with bounded overlap.

This is a polling collector, not a lossless event-stream guarantee. It uses
COPY_TICKS_ALL range queries and count-based overlap suppression. Exact duplicate
events at the same millisecond and same bid/ask are observationally ambiguous.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Callable

from app.data.mt5_readonly import MT5ReadOnlyQuoteSource
from app.data.quote_contract import NormalizedQuote


Fingerprint = tuple[datetime, Decimal, Decimal]


class MT5IncrementalTickCollector:
    """Collect newly observed ticks from a running MT5 terminal.

    The caller controls polling cadence by calling poll_once(end=...). The
    overlap window is a configurable maximum-lateness recovery horizon. Ticks
    arriving later than that horizon may be missed and must be surfaced as a
    known limitation, not silently represented as complete coverage.
    """

    def __init__(
        self,
        source: MT5ReadOnlyQuoteSource,
        *,
        start: datetime,
        overlap: timedelta = timedelta(seconds=5),
        max_ticks: int = 100_000,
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
        self._last_poll_end: datetime | None = None
        self._latest_source_timestamp: datetime | None = None
        self._emitted_counts: Counter[Fingerprint] = Counter()

    @staticmethod
    def _fingerprint(quote: NormalizedQuote) -> Fingerprint:
        return (quote.source_timestamp, quote.bid, quote.ask)

    @property
    def latest_source_timestamp(self) -> datetime | None:
        return self._latest_source_timestamp

    @property
    def last_poll_end(self) -> datetime | None:
        return self._last_poll_end

    def poll_once(self, *, end: datetime) -> tuple[NormalizedQuote, ...]:
        """Return newly observed rows; overlapping rows already emitted are suppressed.

        Rows sharing the same timestamp and bid/ask are counted, not collapsed
        within one response. Across responses, the prior multiplicity is
        suppressed and only an increase in multiplicity is emitted.
        """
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

        rows = self.source.read_history(
            query_start, end_utc, max_ticks=self.max_ticks
        )
        for quote in rows:
            if quote.source_timestamp < query_start or quote.source_timestamp > end_utc:
                raise RuntimeError("MT5 returned a tick outside the requested polling interval")

        # Retain overlap fingerprints only while they can still be returned by
        # the next query. The horizon is explicit and finite.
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

        # Keep the greatest multiplicity observed for each fingerprint so a
        # transiently incomplete response does not cause old rows to be emitted
        # again on the next overlapping poll.
        for fingerprint, count in batch_counts.items():
            self._emitted_counts[fingerprint] = max(
                self._emitted_counts[fingerprint], count
            )

        if rows:
            newest = max(row.source_timestamp for row in rows)
            if self._latest_source_timestamp is None or newest > self._latest_source_timestamp:
                self._latest_source_timestamp = newest
        self._last_poll_end = end_utc
        return tuple(newly_observed)
