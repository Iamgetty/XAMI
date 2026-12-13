from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.data.tickfeed_runtime import TickFeedRuntime, TickFeedRuntimeState

UTC = timezone.utc
NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


class FakePipeline:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0

    def collect_and_archive_once(self):
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return SimpleNamespace(archived_event_ids=tuple(range(outcome)))


def test_runtime_construction_does_not_poll_and_run_once_tracks_success():
    pipeline = FakePipeline([2])
    runtime = TickFeedRuntime(pipeline, clock=lambda: NOW)
    assert pipeline.calls == 0
    result = runtime.run_once()
    assert len(result.archived_event_ids) == 2
    snapshot = runtime.snapshot()
    assert snapshot.polls_succeeded == 1
    assert snapshot.archived_events == 2
    assert snapshot.last_success_at == NOW
    assert snapshot.state is TickFeedRuntimeState.RUNNING


def test_failed_cycle_records_degraded_state_and_bounded_backoff():
    pipeline = FakePipeline([RuntimeError("temporary upstream failure")])
    runtime = TickFeedRuntime(
        pipeline, base_backoff_seconds=2, max_backoff_seconds=5,
        clock=lambda: NOW,
    )
    with pytest.raises(RuntimeError, match="temporary"):
        runtime.run_once()
    snapshot = runtime.snapshot()
    assert snapshot.state is TickFeedRuntimeState.DEGRADED
    assert snapshot.polls_failed == 1
    assert snapshot.consecutive_failures == 1
    assert snapshot.next_retry_seconds == 2
    assert snapshot.last_error == "RuntimeError"
    assert "temporary upstream failure" not in snapshot.last_error


def test_backoff_doubles_and_is_capped():
    runtime = TickFeedRuntime(
        FakePipeline([]), base_backoff_seconds=2, max_backoff_seconds=5,
        clock=lambda: NOW,
    )
    assert runtime._backoff(1) == 2
    assert runtime._backoff(2) == 4
    assert runtime._backoff(3) == 5
    assert runtime._backoff(10) == 5


def test_success_resets_consecutive_failure_state():
    pipeline = FakePipeline([
        RuntimeError("temporary"),
        1,
    ])
    runtime = TickFeedRuntime(pipeline, clock=lambda: NOW)
    with pytest.raises(RuntimeError):
        runtime.run_once()
    runtime.run_once()
    snapshot = runtime.snapshot()
    assert snapshot.polls_failed == 1
    assert snapshot.polls_succeeded == 1
    assert snapshot.consecutive_failures == 0
    assert snapshot.next_retry_seconds == runtime.poll_interval_seconds
    assert snapshot.last_error is None


@pytest.mark.parametrize("kwargs", [
    {"poll_interval_seconds": 0},
    {"base_backoff_seconds": 0},
    {"max_backoff_seconds": 0},
    {"base_backoff_seconds": 5, "max_backoff_seconds": 4},
])
def test_invalid_runtime_timing_is_rejected(kwargs):
    with pytest.raises(ValueError):
        TickFeedRuntime(FakePipeline([]), **kwargs)


def test_runtime_requires_pipeline_contract():
    with pytest.raises(TypeError, match="collect_and_archive_once"):
        TickFeedRuntime(object())


def test_background_runtime_start_is_idempotent_and_stops_cleanly():
    import threading

    class LoopPipeline:
        def __init__(self):
            self.started = threading.Event()
            self.calls = 0

        def collect_and_archive_once(self):
            self.calls += 1
            self.started.set()
            return SimpleNamespace(archived_event_ids=())

    pipeline = LoopPipeline()
    runtime = TickFeedRuntime(pipeline, poll_interval_seconds=0.01, clock=lambda: NOW)
    first = runtime.start()
    second = runtime.start()
    assert first.state is TickFeedRuntimeState.RUNNING
    assert second.thread_alive
    assert pipeline.started.wait(1)
    assert runtime.stop(timeout=1)
    snapshot = runtime.snapshot()
    assert snapshot.state is TickFeedRuntimeState.STOPPED
    assert not snapshot.thread_alive
    assert snapshot.polls_succeeded >= 1


def test_stop_reports_timeout_for_inflight_poll_then_completes():
    import threading

    class BlockingPipeline:
        def __init__(self):
            self.entered = threading.Event()
            self.second_entered = threading.Event()
            self.release = threading.Event()

        def collect_and_archive_once(self):
            self.entered.set()
            self.release.wait(2)
            return SimpleNamespace(archived_event_ids=())

    pipeline = BlockingPipeline()
    runtime = TickFeedRuntime(pipeline, poll_interval_seconds=0.01, clock=lambda: NOW)
    runtime.start()
    assert pipeline.entered.wait(1)
    assert runtime.stop(timeout=0.01) is False
    pipeline.release.set()
    assert runtime.stop(timeout=1) is True
    snapshot = runtime.snapshot()
    assert snapshot.state is TickFeedRuntimeState.STOPPED
    assert not snapshot.thread_alive


def test_run_once_serializes_manual_and_background_poll_cycles():
    import threading

    class GuardPipeline:
        def __init__(self):
            self.guard = threading.Lock()
            self.entered = threading.Event()
            self.second_entered = threading.Event()
            self.release = threading.Event()
            self.calls = 0
            self.active = 0
            self.max_active = 0

        def collect_and_archive_once(self):
            with self.guard:
                self.calls += 1
                call_number = self.calls
                self.active += 1
                self.max_active = max(self.max_active, self.active)
                if call_number == 1:
                    self.entered.set()
                else:
                    self.second_entered.set()
            try:
                if call_number == 1:
                    assert self.release.wait(2)
                return SimpleNamespace(archived_event_ids=())
            finally:
                with self.guard:
                    self.active -= 1

    pipeline = GuardPipeline()
    runtime = TickFeedRuntime(pipeline, clock=lambda: NOW)
    first = threading.Thread(target=runtime.run_once)
    second_started = threading.Event()

    def second_cycle():
        second_started.set()
        runtime.run_once()

    first.start()
    assert pipeline.entered.wait(1)
    second = threading.Thread(target=second_cycle)
    second.start()
    assert second_started.wait(1)
    # The second caller must not enter the shared collector while its first
    # pending batch is still being archived.
    assert not pipeline.second_entered.wait(0.05)
    assert pipeline.calls == 1
    pipeline.release.set()
    first.join(2)
    second.join(2)
    assert not first.is_alive()
    assert not second.is_alive()
    assert pipeline.calls == 2
    assert pipeline.max_active == 1
    assert runtime.snapshot().polls_succeeded == 2


def test_invalid_completion_clock_does_not_reclassify_committed_archive():
    readings = iter([NOW, datetime(2026, 12, 11, 12, 0)])
    pipeline = FakePipeline([1])
    runtime = TickFeedRuntime(pipeline, clock=lambda: next(readings))

    runtime.run_once()

    snapshot = runtime.snapshot()
    assert pipeline.calls == 1
    assert snapshot.polls_succeeded == 1
    assert snapshot.polls_failed == 0
    assert snapshot.last_success_at == NOW
    assert snapshot.last_error is None
    assert snapshot.state is TickFeedRuntimeState.RUNNING


def test_failure_snapshot_never_retains_exception_message():
    secret = "api-key=do-not-retain"
    runtime = TickFeedRuntime(
        FakePipeline([RuntimeError(secret)]), clock=lambda: NOW
    )

    with pytest.raises(RuntimeError, match="api-key"):
        runtime.run_once()

    snapshot = runtime.snapshot()
    assert snapshot.last_error == "RuntimeError"
    assert secret not in repr(snapshot)
