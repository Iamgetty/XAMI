"""Supervised background runtime for the rights-gated TickFeed archive pipeline.

This is a REST polling worker, not a push stream. It never places orders and
does not bypass the supplier registry or the collector's durable checkpoint.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from threading import Event, Lock, Thread
from typing import Callable

from app.data.tickfeed_archive_pipeline import TickFeedArchivePipeline


class TickFeedRuntimeState(str, Enum):
    STOPPED = "STOPPED"
    RUNNING = "RUNNING"
    DEGRADED = "DEGRADED"


@dataclass(frozen=True, slots=True)
class TickFeedRuntimeSnapshot:
    state: TickFeedRuntimeState
    thread_alive: bool
    polls_succeeded: int
    polls_failed: int
    archived_events: int
    consecutive_failures: int
    last_attempt_at: datetime | None
    last_success_at: datetime | None
    last_error: str | None
    next_retry_seconds: float


class TickFeedRuntime:
    """Explicitly started, stoppable REST poller with bounded exponential backoff.

    The collector enforces the provider's rolling-minute request budget,
    including pagination. This supervisor spaces poll cycles, retries an
    unacknowledged pending batch after failures, and exposes bounded health
    state. A successful cycle only means the archive pipeline returned; it is
    not a claim of complete provider history or millisecond delivery.
    """

    def __init__(
        self,
        pipeline: TickFeedArchivePipeline,
        *,
        poll_interval_seconds: float = 2.0,
        base_backoff_seconds: float = 1.0,
        max_backoff_seconds: float = 60.0,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if not callable(getattr(pipeline, "collect_and_archive_once", None)):
            raise TypeError("pipeline must provide collect_and_archive_once")
        for value, name in (
            (poll_interval_seconds, "poll_interval_seconds"),
            (base_backoff_seconds, "base_backoff_seconds"),
            (max_backoff_seconds, "max_backoff_seconds"),
        ):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
                raise ValueError(f"{name} must be positive")
        if max_backoff_seconds < base_backoff_seconds:
            raise ValueError("max_backoff_seconds must be at least base_backoff_seconds")
        self.pipeline = pipeline
        self.poll_interval_seconds = float(poll_interval_seconds)
        self.base_backoff_seconds = float(base_backoff_seconds)
        self.max_backoff_seconds = float(max_backoff_seconds)
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._stop = Event()
        self._lock = Lock()
        # Public run_once() may be called while the background worker is active.
        # Serialize the complete collect/archive/ack cycle so a shared collector
        # can never have two polls competing for its single pending checkpoint.
        self._cycle_lock = Lock()
        self._thread: Thread | None = None
        self._state = TickFeedRuntimeState.STOPPED
        self._polls_succeeded = 0
        self._polls_failed = 0
        self._archived_events = 0
        self._consecutive_failures = 0
        self._last_attempt_at: datetime | None = None
        self._last_success_at: datetime | None = None
        self._last_error: str | None = None
        self._next_retry_seconds = self.poll_interval_seconds

    def start(self) -> TickFeedRuntimeSnapshot:
        """Start the background poller; construction alone never makes requests."""
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return self._snapshot_locked()
            self._stop.clear()
            self._state = TickFeedRuntimeState.RUNNING
            self._thread = Thread(
                target=self._run, name="xami-tickfeed-rest-runtime", daemon=True
            )
            self._thread.start()
            return self._snapshot_locked()

    def stop(self, *, timeout: float | None = 10.0) -> bool:
        """Request a clean stop. False means an in-flight HTTP call has not returned."""
        if timeout is not None and (
            isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout < 0
        ):
            raise ValueError("timeout must be non-negative or None")
        with self._lock:
            thread = self._thread
            if thread is None or not thread.is_alive():
                self._state = TickFeedRuntimeState.STOPPED
                return True
            self._stop.set()
        thread.join(timeout)
        stopped = not thread.is_alive()
        if stopped:
            with self._lock:
                self._state = TickFeedRuntimeState.STOPPED
        return stopped

    def run_once(self):
        """Execute one serialized poll/archive cycle; exceptions remain visible."""
        with self._cycle_lock:
            attempted = self._clock()
            if attempted.tzinfo is None or attempted.utcoffset() is None:
                raise ValueError("clock must return a timezone-aware datetime")
            with self._lock:
                self._last_attempt_at = attempted.astimezone(timezone.utc)
            try:
                result = self.pipeline.collect_and_archive_once()
            except Exception as exc:
                with self._lock:
                    self._polls_failed += 1
                    self._consecutive_failures += 1
                    self._state = TickFeedRuntimeState.DEGRADED
                    # Exception messages may contain credentials, request details,
                    # or provider response data. Keep health telemetry type-only. 
                    self._last_error = type(exc).__name__
                    self._next_retry_seconds = self._backoff(self._consecutive_failures)
                raise
            with self._lock:
                self._polls_succeeded += 1
                self._archived_events += len(result.archived_event_ids)
                self._consecutive_failures = 0
                # The archive transaction has already succeeded. A faulty second
                # clock sample must not reclassify committed data as a failed poll.
                # Fall back to the validated attempt timestamp if it is unusable.
                try:
                    completed = self._clock()
                    if completed.tzinfo is None or completed.utcoffset() is None:
                        raise ValueError("clock must return a timezone-aware datetime")
                    self._last_success_at = completed.astimezone(timezone.utc)
                except Exception:
                    self._last_success_at = attempted.astimezone(timezone.utc)
                self._last_error = None
                self._next_retry_seconds = self.poll_interval_seconds
                self._state = TickFeedRuntimeState.RUNNING
            return result

    def snapshot(self) -> TickFeedRuntimeSnapshot:
        with self._lock:
            return self._snapshot_locked()

    def _snapshot_locked(self) -> TickFeedRuntimeSnapshot:
        alive = self._thread is not None and self._thread.is_alive()
        return TickFeedRuntimeSnapshot(
            state=self._state,
            thread_alive=alive,
            polls_succeeded=self._polls_succeeded,
            polls_failed=self._polls_failed,
            archived_events=self._archived_events,
            consecutive_failures=self._consecutive_failures,
            last_attempt_at=self._last_attempt_at,
            last_success_at=self._last_success_at,
            last_error=self._last_error,
            next_retry_seconds=self._next_retry_seconds,
        )

    def _backoff(self, failures: int) -> float:
        return min(
            self.base_backoff_seconds * (2 ** min(failures - 1, 30)),
            self.max_backoff_seconds,
        )

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.run_once()
            except Exception:
                # Error detail is retained in the bounded snapshot; credentials
                # and provider response bodies are never logged by this worker.
                pass
            with self._lock:
                delay = (
                    self._next_retry_seconds
                    if self._consecutive_failures
                    else self.poll_interval_seconds
                )
            if self._stop.wait(delay):
                break
        with self._lock:
            self._state = TickFeedRuntimeState.STOPPED
