"""Bounded, loss-visible handoff from quote ingestion to market intelligence.

Queue admission and downstream processing use separate locks: a slow aggregator
must not block incoming submissions. A dedicated consumer lock preserves FIFO
single-consumer semantics while the in-flight head remains visible as pending.
The raw archive remains the durable recovery source for rejected submissions.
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
    """Bounded FIFO handoff with concurrent admission and serialized processing.

    The queue is global across feeds; the downstream aggregator preserves
    provider/feed isolation. The in-flight head remains in the queue until
    downstream ingestion succeeds, so failures preserve it for retry. Queue
    admission is never held hostage by a slow downstream aggregation call.
    """

    def __init__(self, aggregator: OneSecondAggregator, *, capacity: int = 10_000):
        if not isinstance(capacity, int) or isinstance(capacity, bool) or capacity < 1:
            raise ValueError("capacity must be a positive integer")
        self.aggregator = aggregator
        self.capacity = capacity
        self._pending: deque[NormalizedQuote] = deque()
        self._lock = Lock()
        self._consumer_lock = Lock()
        self._pending_event = Event()
        self._accepted = 0
        self._processed = 0
        self._rejected_full = 0

    def submit(self, quote: NormalizedQuote) -> None:
        """Queue one validated quote or raise without evicting older events."""
        with self._lock:
            if len(self._pending) >= self.capacity:
                self._rejected_full += 1
                raise EventQueueFull(
                    "pending quote capacity reached; event remains in raw archive for replay"
                )
            self._pending.append(quote)
            self._accepted += 1
            self._pending_event.set()

    def process_one(self) -> bool:
        """Process the oldest pending quote; return False when the queue is empty.

        Only one consumer may execute downstream ingestion at a time. The queue
        lock is released during aggregation, allowing producers to append. The
        head remains pending until successful completion; an exception leaves
        it in place and propagates to the caller.
        """
        with self._consumer_lock:
            with self._lock:
                if not self._pending:
                    return False
                quote = self._pending[0]

            # Never hold the producer/queue lock while downstream code runs.
            self.aggregator.ingest(quote)

            with self._lock:
                # The consumer lock guarantees no other consumer can remove
                # this head; producers can only append to the right.
                if not self._pending or self._pending[0] is not quote:
                    raise RuntimeError("queue head changed during serialized processing")
                self._pending.popleft()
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
        with self._lock:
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
