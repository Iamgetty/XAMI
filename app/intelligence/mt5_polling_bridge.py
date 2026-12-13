"""Paper-only handoff from incremental MT5 history polling to XAMI intelligence.

This bridge deliberately does not call the raw-byte archive or feed-health
latency monitor: MT5 historical query completion is not the original event
receive time, and terminal structures are not original wire payload bytes.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from app.data.mt5_polling import MT5IncrementalTickCollector, MTPollMetrics
from app.data.mt5_checkpoint import MT5CheckpointStore
from app.intelligence.decision_engine import DecisionSnapshot, IntegratedDecisionEngine


@dataclass(frozen=True, slots=True)
class MT5IntelligencePoll:
    collection: MTPollMetrics
    decisions: tuple[DecisionSnapshot, ...]
    late_or_non_increasing_count: int
    latest_skipped_timestamp: datetime | None
    poll_gap_seconds: float | None = None
    continuity_break: bool = False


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

    def save_checkpoint(self, store: MT5CheckpointStore) -> None:
        """Atomically persist collector and decision-window state after handoff commits."""
        if self._last_processed_timestamp != self.engine._last_timestamp:
            raise RuntimeError("bridge and decision-engine cursors are inconsistent")
        # Key the durable checkpoint by canonical XAMI instrument. The nested
        # collector state retains and validates the exact broker symbol.
        store.save(
            feed_id=self.collector.source.feed_id,
            symbol="XAUUSD",
            state={
                "bridge_version": 1,
                "collector": self.collector.checkpoint_state(),
                "engine": self.engine.checkpoint_state(),
                "last_processed_timestamp": (
                    self._last_processed_timestamp.isoformat()
                    if self._last_processed_timestamp else None
                ),
            },
        )

    def load_checkpoint(self, store: MT5CheckpointStore) -> bool:
        """Restore collector and engine together; never restore only one side."""
        state = store.load(
            feed_id=self.collector.source.feed_id,
            symbol="XAUUSD",
        )
        if state is None:
            return False
        if not isinstance(state, dict) or state.get("bridge_version") != 1:
            raise ValueError("unsupported MT5 intelligence checkpoint version")
        collector_state = state.get("collector")
        engine_state = state.get("engine")
        if not isinstance(collector_state, dict) or not isinstance(engine_state, dict):
            raise ValueError("MT5 intelligence checkpoint is incomplete")
        raw_cursor = state.get("last_processed_timestamp")
        if raw_cursor is None:
            cursor = None
        else:
            if not isinstance(raw_cursor, str):
                raise ValueError("bridge checkpoint cursor must be an ISO timestamp")
            try:
                cursor = datetime.fromisoformat(raw_cursor)
            except ValueError as exc:
                raise ValueError("bridge checkpoint cursor is invalid") from exc
            if cursor.tzinfo is None or cursor.utcoffset() is None:
                raise ValueError("bridge checkpoint cursor must be timezone-aware")
            cursor = cursor.astimezone(timezone.utc)
        if (
            self._last_processed_timestamp is not None
            or self.collector.last_poll_end is not None
            or self.engine._ticks
            or self.engine._source is not None
        ):
            raise RuntimeError("bridge checkpoint can only be restored into a fresh bridge")

        # Validate both halves before mutating either live object. A corrupt engine
        # checkpoint must not leave the collector advanced without its matching window.
        candidate_collector = MT5IncrementalTickCollector(
            self.collector.source,
            start=self.collector.start,
            overlap=self.collector.overlap,
            max_ticks=self.collector.max_ticks,
            monotonic_ns=self.collector.monotonic_ns,
        )
        candidate_collector.restore_checkpoint(collector_state)
        from app.intelligence.decision_engine import IntegratedDecisionEngine
        candidate_engine = IntegratedDecisionEngine(self.engine.config)
        candidate_engine.restore_checkpoint(engine_state)
        if cursor != candidate_engine._last_timestamp:
            raise ValueError("bridge cursor does not match decision-engine checkpoint")
        if cursor is not None and (
            candidate_collector.latest_source_timestamp is None
            or candidate_collector.last_poll_end is None
            or cursor > candidate_collector.last_poll_end
        ):
            raise ValueError("bridge cursor is outside the collector checkpoint range")

        self.collector.restore_checkpoint(collector_state)
        self.engine.restore_checkpoint(engine_state)
        self._last_processed_timestamp = cursor
        return True

    def poll_once(self, *, end: datetime) -> MT5IntelligencePoll:
        # Keep a rollback point before collection mutates its cursor/deduplication
        # state. Engine updates are applied to a candidate engine and committed
        # only after the entire batch has been processed successfully.
        collector_before = self.collector.checkpoint_state()
        prior_engine = self.engine
        prior_cursor = self._last_processed_timestamp
        # The collector already handles terminal-query failures transactionally
        # and records their failure counters. Do not roll those counters back.
        quotes = self.collector.poll_once(end=end)
        metrics = self.collector.last_metrics
        if metrics is None:
            raise RuntimeError("collector completed without successful poll metrics")
        continuity_break = (
            metrics.poll_gap is not None
            and metrics.poll_gap > self.collector.overlap
        )
        try:
            candidate_engine = (
                IntegratedDecisionEngine(prior_engine.config)
                if continuity_break
                else IntegratedDecisionEngine(prior_engine.config)
            )
            candidate_cursor = None if continuity_break else prior_cursor
            if not continuity_break:
                candidate_engine.restore_checkpoint(prior_engine.checkpoint_state())

            decisions: list[DecisionSnapshot] = []
            skipped = 0
            latest_skipped = None
            for quote in quotes:
                if candidate_cursor is not None and quote.source_timestamp <= candidate_cursor:
                    skipped += 1
                    latest_skipped = quote.source_timestamp
                    continue
                decision = candidate_engine.update(quote.to_tick())
                decisions.append(decision)
                candidate_cursor = quote.source_timestamp

        except Exception:
            self.collector.rollback_to_checkpoint(collector_before)
            raise

        # Commit the staged engine/cursor only after every quote in the batch
        # has been accepted. The collector's successful poll is now paired with
        # the complete decision batch in memory.
        self.engine = candidate_engine
        self._last_processed_timestamp = candidate_cursor
        return MT5IntelligencePoll(
            collection=metrics,
            decisions=tuple(decisions),
            late_or_non_increasing_count=skipped,
            latest_skipped_timestamp=latest_skipped,
            poll_gap_seconds=(
                metrics.poll_gap.total_seconds()
                if metrics.poll_gap is not None else None
            ),
            continuity_break=continuity_break,
        )
