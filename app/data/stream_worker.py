"""Supervised background worker for bounded XAUUSD quote processing.

The worker consumes only already-archived, normalized quotes from the bounded
processor. It does not own a provider connection or perform network I/O.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from threading import Lock, Thread

from app.data.bounded_quote_processor import BoundedQuoteProcessor


class WorkerState(str, Enum):
    CREATED = "CREATED"
    RUNNING = "RUNNING"
    STOPPING = "STOPPING"
    STOPPED = "STOPPED"
    FAILED = "FAILED"


@dataclass(frozen=True, slots=True)
class WorkerSnapshot:
    state: WorkerState
    processed_events: int
    batches: int
    last_error: str | None
    thread_alive: bool


class SupervisedQuoteWorker:
    """Wake-on-submit worker with bounded batches and graceful drain-on-stop.

    Downstream failures are surfaced as FAILED and leave the queue head pending
    for an explicit restart or offline investigation. No quote is skipped.
    """

    def __init__(
        self,
        processor: BoundedQuoteProcessor,
        *,
        batch_size: int = 500,
        idle_wait_seconds: float = 1.0,
        thread_name: str = "xami-quote-worker",
    ) -> None:
        if not isinstance(batch_size, int) or isinstance(batch_size, bool) or batch_size < 1:
            raise ValueError("batch_size must be a positive integer")
        if idle_wait_seconds <= 0:
            raise ValueError("idle_wait_seconds must be positive")
        if not isinstance(thread_name, str) or not thread_name.strip():
            raise ValueError("thread_name is required")
        self.processor = processor
        self.batch_size = batch_size
        self.idle_wait_seconds = idle_wait_seconds
        self.thread_name = thread_name
        self._lock = Lock()
        self._stop_requested = False
        self._drain_on_stop = True
        self._thread: Thread | None = None
        self._state = WorkerState.CREATED
        self._processed_events = 0
        self._batches = 0
        self._last_error: str | None = None

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                raise RuntimeError("worker is already running")
            if self._state is WorkerState.STOPPING:
                raise RuntimeError("worker is still stopping")
            self._stop_requested = False
            self._last_error = None
            self._state = WorkerState.RUNNING
            self._thread = Thread(
                target=self._run,
                name=self.thread_name,
                daemon=False,
            )
            self._thread.start()

    def stop(self, *, drain: bool = True, timeout: float | None = 10.0) -> bool:
        """Request stop; optionally drain queued events before thread exit.

        Returns True when the thread has exited. A False result means the caller
        must continue waiting or investigate; it does not mean work was dropped.
        """
        if timeout is not None and timeout < 0:
            raise ValueError("timeout must be non-negative or None")
        with self._lock:
            thread = self._thread
            if thread is None:
                self._state = WorkerState.STOPPED
                return True
            if not thread.is_alive():
                return self._state is not WorkerState.FAILED
            self._stop_requested = True
            self._drain_on_stop = drain
            self._state = WorkerState.STOPPING
        # Wake an idle worker so it can observe the stop request promptly.
        self.processor.wake()
        thread.join(timeout)
        return not thread.is_alive()

    def snapshot(self) -> WorkerSnapshot:
        with self._lock:
            thread_alive = self._thread.is_alive() if self._thread else False
            return WorkerSnapshot(
                state=self._state,
                processed_events=self._processed_events,
                batches=self._batches,
                last_error=self._last_error,
                thread_alive=thread_alive,
            )

    def _run(self) -> None:
        try:
            while True:
                with self._lock:
                    stopping = self._stop_requested
                    drain_on_stop = self._drain_on_stop
                if stopping:
                    if not drain_on_stop:
                        break
                    count = self.processor.drain(max_events=self.batch_size)
                    self._record_batch(count)
                    if count == 0:
                        break
                    continue

                self.processor.wait_for_pending(timeout=self.idle_wait_seconds)
                # A stop request may arrive while the worker is waiting. Honor
                # stop(drain=False) before beginning another batch; drain=True
                # returns to the top-level shutdown branch and drains explicitly.
                with self._lock:
                    stopping = self._stop_requested
                    drain_on_stop = self._drain_on_stop
                if stopping:
                    if not drain_on_stop:
                        break
                    continue
                # The wait can wake on an event or time out. Drain one bounded
                # batch; a still-nonempty queue keeps its event set for next loop.
                count = self.processor.drain(max_events=self.batch_size)
                self._record_batch(count)
        except Exception as exc:
            with self._lock:
                self._last_error = f"{type(exc).__name__}: {exc}"
                self._state = WorkerState.FAILED
            return

        with self._lock:
            if self._state is not WorkerState.FAILED:
                self._state = WorkerState.STOPPED

    def _record_batch(self, count: int) -> None:
        if count <= 0:
            return
        with self._lock:
            self._processed_events += count
            self._batches += 1
