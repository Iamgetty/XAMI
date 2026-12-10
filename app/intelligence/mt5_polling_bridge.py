"""Paper-only handoff from incremental MT5 history polling to XAMI intelligence.

This bridge deliberately does not call the raw-byte archive or feed-health
latency monitor: MT5 historical query completion is not the original event
receive time, and terminal structures are not original wire payload bytes.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.data.mt5_polling import MT5IncrementalTickCollector, MTPollMetrics
from app.intelligence.decision_engine import DecisionSnapshot, IntegratedDecisionEngine


@dataclass(frozen=True, slots=True)
class MT5IntelligencePoll:
    collection: MTPollMetrics
    decisions: tuple[DecisionSnapshot, ...]
    late_or_non_increasing_count: int
    latest_skipped_timestamp: datetime | None


class MT5PollingIntelligenceBridge:
    """Feed newly observed chronological MT5 quotes into a paper engine.

    Events arriving late within the collector overlap are counted and skipped
    if their source timestamp is not newer than the last engine input. The
    decision engine is strictly chronological and cannot safely rewind state.
    This is not a lossless replay, live-latency monitor or execution adapter.
    """

    def __init__(
        self,
        collector: MT5IncrementalTickCollector,
        *,
        engine: IntegratedDecisionEngine | None = None,
    ) -> None:
        self.collector = collector
        self.engine = engine or IntegratedDecisionEngine()
        self._last_processed_timestamp: datetime | None = None

    @property
    def last_processed_timestamp(self) -> datetime | None:
        return self._last_processed_timestamp

    def poll_once(self, *, end: datetime) -> MT5IntelligencePoll:
        quotes = self.collector.poll_once(end=end)
        decisions: list[DecisionSnapshot] = []
        skipped = 0
        latest_skipped = None

        for quote in quotes:
            if (
                self._last_processed_timestamp is not None
                and quote.source_timestamp <= self._last_processed_timestamp
            ):
                skipped += 1
                latest_skipped = quote.source_timestamp
                continue
            decision = self.engine.update(quote.to_tick())
            decisions.append(decision)
            self._last_processed_timestamp = quote.source_timestamp

        metrics = self.collector.last_metrics
        if metrics is None:
            raise RuntimeError("collector completed without successful poll metrics")
        return MT5IntelligencePoll(
            collection=metrics,
            decisions=tuple(decisions),
            late_or_non_increasing_count=skipped,
            latest_skipped_timestamp=latest_skipped,
        )
