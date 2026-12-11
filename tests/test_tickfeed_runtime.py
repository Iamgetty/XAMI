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
    assert "temporary upstream failure" in snapshot.last_error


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
