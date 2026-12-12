"""Supervised, read-only runtime for Exness MT5 polling and paper decisions.

The runtime wraps the existing transactional collector/decision bridge. It
persists the paired checkpoint only after a complete successful poll handoff.
It never submits, modifies, or cancels broker orders.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from threading import Event, Lock, RLock, Thread
from typing import Callable

class MT5RuntimeState(str, Enum):
    STOPPED = "STOPPED"
    STARTING = "STARTING"
    HEALTHY = "HEALTHY"
    DEGRADED = "DEGRADED"
    CONTINUITY_BREAK = "CONTINUITY_BREAK"


@dataclass(frozen=True, slots=True)
class MT5RuntimeSnapshot:
    state: MT5RuntimeState
    thread_alive: bool
    successful_polls: int
    failed_polls: int
    decisions_emitted: int
    last_attempt_at: datetime | None
    last_success_at: datetime | None
    last_error_type: str | None
    last_error: str | None
    last_source_timestamp: datetime | None
    next_poll_seconds: float


class MT5PollingRuntime:
    """Explicitly started/stoppable poll supervisor with durable recovery."""

    def __init__(
        self,
        bridge: MT5PollingIntelligenceBridge,
        checkpoint_store: MT5CheckpointStore,
        *,
        poll_interval_seconds: float = 0.25,
        base_backoff_seconds: float = 0.5,
        max_backoff_seconds: float = 30.0,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if (
            not callable(getattr(bridge, "poll_once", None))
            or not callable(getattr(bridge, "save_checkpoint", None))
            or not callable(getattr(bridge, "load_checkpoint", None))
        ):
            raise TypeError("bridge must provide poll_once, save_checkpoint and load_checkpoint")
        if not callable(getattr(checkpoint_store, "save", None)):
            raise TypeError("checkpoint_store must provide durable save")
        for value, name in (
            (poll_interval_seconds, "poll_interval_seconds"),
            (base_backoff_seconds, "base_backoff_seconds"),
            (max_backoff_seconds, "max_backoff_seconds"),
        ):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
                raise ValueError(f"{name} must be positive")
        if max_backoff_seconds < base_backoff_seconds:
            raise ValueError("max_backoff_seconds must be at least base_backoff_seconds")
        self.bridge = bridge
        self.checkpoint_store = checkpoint_store
        self.poll_interval_seconds = float(poll_interval_seconds)
        self.base_backoff_seconds = float(base_backoff_seconds)
        self.max_backoff_seconds = float(max_backoff_seconds)
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._stop = Event()
        self._lock = Lock()
        # Serialize restore/start/stop transitions across concurrent callers.
        self._lifecycle_lock = RLock()
        self._cycle_lock = Lock()
        self._thread: Thread | None = None
        self._state = MT5RuntimeState.STOPPED
        self._successful_polls = 0
        self._failed_polls = 0
        self._decisions_emitted = 0
        self._last_attempt_at = None
        self._last_success_at = None
        self._last_error_type = None
        self._last_error = None
        self._next_poll_seconds = self.poll_interval_seconds
        self._restore_attempted = False

    def restore(self) -> bool:
        """Restore paired collector/engine state before starting the worker."""
        with self._lifecycle_lock, self._lock:
            if self._thread is not None and self._thread.is_alive():
                raise RuntimeError("cannot restore while the runtime is active")
            restored = self.bridge.load_checkpoint(self.checkpoint_store)
            self._restore_attempted = True
            return restored

    def start(self) -> MT5RuntimeSnapshot:
        # A fresh process must restore the paired collector/engine checkpoint
        # before its first poll; otherwise overlap suppression and model windows
        # silently restart from empty state. Lifecycle transitions are serialized
        # so concurrent start calls cannot both restore the same live bridge.
        with self._lifecycle_lock:
            with self._lock:
                should_restore = not self._restore_attempted
            if should_restore:
                self.restore()
            with self._lock:
                if self._thread is not None and self._thread.is_alive():
                    return self._snapshot_locked()
                self._stop.clear()
                self._state = MT5RuntimeState.STARTING
                self._thread = Thread(target=self._run, name="xami-exness-mt5-runtime", daemon=True)
                self._thread.start()
                return self._snapshot_locked()

    def stop(self, *, timeout: float | None = 10.0) -> bool:
        if timeout is not None and (
            isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout < 0
        ):
            raise ValueError("timeout must be non-negative or None")
        with self._lifecycle_lock:
            with self._lock:
                thread = self._thread
                if thread is None or not thread.is_alive():
                    self._state = MT5RuntimeState.STOPPED
                    return True
                self._stop.set()
            thread.join(timeout)
            stopped = not thread.is_alive()
            if stopped:
                with self._lock:
                    self._state = MT5RuntimeState.STOPPED
            return stopped

    def run_once(self):
        """Poll once and persist the paired checkpoint after successful handoff."""
        with self._cycle_lock:
            attempted = self._clock()
            if not isinstance(attempted, datetime) or attempted.tzinfo is None or attempted.utcoffset() is None:
                raise ValueError("clock must return a timezone-aware datetime")
            with self._lock:
                self._last_attempt_at = attempted.astimezone(timezone.utc)
            try:
                result = self.bridge.poll_once(end=attempted)
                # This is the commit point: no checkpoint cursor advances until
                # the full collector batch has been accepted by the paper engine.
                self.bridge.save_checkpoint(self.checkpoint_store)
            except Exception as exc:
                with self._lock:
                    self._failed_polls += 1
                    self._last_error_type = type(exc).__name__
                    self._last_error = str(exc)[:500]
                    self._state = MT5RuntimeState.DEGRADED
                    self._next_poll_seconds = self._backoff(self._failed_polls)
                raise
            completed = self._clock()
            if not isinstance(completed, datetime) or completed.tzinfo is None or completed.utcoffset() is None:
                raise ValueError("clock must return a timezone-aware datetime")
            with self._lock:
                self._successful_polls += 1
                self._decisions_emitted += len(result.decisions)
                self._last_success_at = completed.astimezone(timezone.utc)
                self._last_error_type = None
                self._last_error = None
                self._next_poll_seconds = self.poll_interval_seconds
                self._state = (
                    MT5RuntimeState.CONTINUITY_BREAK
                    if result.continuity_break else MT5RuntimeState.HEALTHY
                )
            return result

    def snapshot(self) -> MT5RuntimeSnapshot:
        with self._lock:
            return self._snapshot_locked()

    def _snapshot_locked(self) -> MT5RuntimeSnapshot:
        thread_alive = self._thread is not None and self._thread.is_alive()
        return MT5RuntimeSnapshot(
            state=self._state,
            thread_alive=thread_alive,
            successful_polls=self._successful_polls,
            failed_polls=self._failed_polls,
            decisions_emitted=self._decisions_emitted,
            last_attempt_at=self._last_attempt_at,
            last_success_at=self._last_success_at,
            last_error_type=self._last_error_type,
            last_error=self._last_error,
            last_source_timestamp=self.bridge.last_processed_timestamp,
            next_poll_seconds=self._next_poll_seconds,
        )

    def _backoff(self, failures: int) -> float:
        return min(self.base_backoff_seconds * (2 ** min(failures - 1, 30)),
                   self.max_backoff_seconds)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.run_once()
            except Exception:
                # Snapshot carries bounded error detail; no credentials or raw
                # provider payloads are logged by the supervisor.
                pass
            with self._lock:
                delay = self._next_poll_seconds
            if self._stop.wait(delay):
                break
        with self._lock:
            self._state = MT5RuntimeState.STOPPED
