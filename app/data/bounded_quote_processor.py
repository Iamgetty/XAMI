"""Bounded, loss-visible handoff from quote ingestion to market intelligence.

This is a synchronous pull-based queue. It applies backpressure rather than
silently dropping events when the consumer falls behind. The raw archive must
be the durable recovery source for messages rejected due to a full queue.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from threading import Event, Lock

from app.data.one_second_aggregator import OneSecondAggregator
from app.data.quote_contract import NormalizedQuote


class EventQueueFull(RuntimeError):
    """Raised when bounded pending capacity is exhausted; no event is discarded."""


@dataclass(frozen=True, slots=True)
class QueueStats:
    capacity: int
    pending: int
    accepted: int
    processed: int
    rejected_full: int


class BoundedQuoteProcessor:
    """Bounded FIFO handoff with explicit backpressure and deterministic draining.

    The queue is global across feeds; the downstream aggregator preserves
    provider/feed isolation. A short-held queue lock protects FIFO storage and
    counters, while a separate consumer lock serializes downstream processing.
    Submission therefore remains available while aggregation is in progress.
    """

    def __init__(self, aggregator: OneSecondAggregator, *, capacity: int = 10_000):
        if not isinstance(capacity, int) or isinstance(capacity, bool) or capacity < 1:
            raise ValueError("capacity must be a positive integer")
        self.aggregator = aggregator
        self.capacity = capacity
        self._pending: deque[NormalizedQuote] = deque()
        self._queue_lock = Lock()
        self._consumer_lock = Lock()
        self._pending_event = Event()
        self._accepted = 0
        self._processed = 0
        self._rejected_full = 0

    def submit(self, quote: NormalizedQuote) -> None:
        """Queue one validated quote or raise without evicting older events."""
        with self._queue_lock:
            if len(self._pending) >= self.capacity:
                self._rejected_full += 1
                raise EventQueueFull(
                    "pending quote capacity reached; event remains in raw archive for replay"
                )
            self._pending.append(quote)
            self._accepted += 1
            self._pending_event.set()

    def process_one(self) -> bool:
        """Process the oldest pending quote; return False when the queue is empty."""
        # Only one consumer may own the FIFO head at a time. Do not hold the
        # queue lock during downstream work: producers must remain able to append.
        with self._consumer_lock:
            with self._queue_lock:
                if not self._pending:
                    return False
                quote = self._pending[0]

            # Keep the head in place if the downstream processor raises.
            self.aggregator.ingest(quote)

            with self._queue_lock:
                # Producers only append, and other consumers are excluded, so
                # the original head remains the next item until this succeeds.
                completed = self._pending.popleft()
                if completed is not quote:
                    raise RuntimeError("queue head changed during serialized processing")
                self._processed += 1
                if not self._pending:
                    self._pending_event.clear()
                return True

    def drain(self, *, max_events: int | None = None) -> int:
        """Process up to max_events; None drains the current queue completely."""
        if max_events is not None and (
            not isinstance(max_events, int) or isinstance(max_events, bool) or max_events < 0
        ):
            raise ValueError("max_events must be a non-negative integer or None")
        processed = 0
        while max_events is None or processed < max_events:
            if not self.process_one():
                break
            processed += 1
        return processed

    def stats(self) -> QueueStats:
        with self._queue_lock:
            return QueueStats(
                capacity=self.capacity,
                pending=len(self._pending),
                accepted=self._accepted,
                processed=self._processed,
                rejected_full=self._rejected_full,
            )

    def wait_for_pending(self, timeout: float | None = None) -> bool:
        """Wait until pending work exists; return False when the timeout expires."""
        if timeout is not None and timeout < 0:
            raise ValueError("timeout must be non-negative or None")
        return self._pending_event.wait(timeout)

    def wake(self) -> None:
        """Wake a waiting consumer so it can observe a lifecycle signal."""
        self._pending_event.set()
