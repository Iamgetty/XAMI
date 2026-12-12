from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.data.mt5_runtime import MT5PollingRuntime, MT5RuntimeState
from app.data.mt5_checkpoint import MT5CheckpointStore
from tests.test_mt5_polling_bridge import make_bridge, quote, START

UTC = timezone.utc
T0 = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)


class FakeStore:
    def __init__(self):
        self.saves = 0

    def save(self, **kwargs):
        self.saves += 1


class FakeBridge:
    def __init__(self, *, fail=False, continuity_break=False):
        self.fail = fail
        self.continuity_break = continuity_break
        self.saved = 0
        self.restored = 0
        self.last_processed_timestamp = T0

    def poll_once(self, *, end):
        if self.fail:
            raise RuntimeError("terminal unavailable")
        return SimpleNamespace(
            decisions=(object(), object()),
            continuity_break=self.continuity_break,
        )

    def save_checkpoint(self, store):
        self.saved += 1

    def load_checkpoint(self, store):
        self.restored += 1
        return True


def test_successful_poll_commits_checkpoint_and_updates_health():
    times = iter([T0, T0 + timedelta(milliseconds=10)])
    bridge, store = FakeBridge(), FakeStore()
    runtime = MT5PollingRuntime(
        bridge, store, clock=lambda: next(times), poll_interval_seconds=0.1,
    )
    result = runtime.run_once()
    snapshot = runtime.snapshot()
    assert len(result.decisions) == 2
    assert bridge.saved == 1
    assert snapshot.successful_polls == 1
    assert snapshot.decisions_emitted == 2
    assert snapshot.state == MT5RuntimeState.HEALTHY
    assert snapshot.last_source_timestamp == T0
    assert snapshot.last_error is None


def test_failed_poll_does_not_commit_checkpoint_and_enters_backoff():
    bridge, store = FakeBridge(fail=True), FakeStore()
    runtime = MT5PollingRuntime(
        bridge, store, clock=lambda: T0, base_backoff_seconds=2,
        max_backoff_seconds=8,
    )
    with pytest.raises(RuntimeError, match="terminal unavailable"):
        runtime.run_once()
    snapshot = runtime.snapshot()
    assert bridge.saved == 0
    assert store.saves == 0
    assert snapshot.failed_polls == 1
    assert snapshot.state == MT5RuntimeState.DEGRADED
    assert snapshot.last_error_type == "RuntimeError"
    assert snapshot.next_poll_seconds == 2


def test_continuity_break_is_exposed_and_not_reported_as_healthy():
    times = iter([T0, T0 + timedelta(milliseconds=1)])
    runtime = MT5PollingRuntime(
        FakeBridge(continuity_break=True), FakeStore(),
        clock=lambda: next(times),
    )
    runtime.run_once()
    assert runtime.snapshot().state == MT5RuntimeState.CONTINUITY_BREAK


@pytest.mark.parametrize("kwargs", [
    {"poll_interval_seconds": 0},
    {"base_backoff_seconds": 0},
    {"base_backoff_seconds": 2, "max_backoff_seconds": 1},
])
def test_runtime_rejects_invalid_timing_configuration(kwargs):
    with pytest.raises(ValueError):
        MT5PollingRuntime(FakeBridge(), FakeStore(), **kwargs)


def test_runtime_rejects_naive_clock_before_polling():
    runtime = MT5PollingRuntime(
        FakeBridge(), FakeStore(), clock=lambda: datetime(2026, 12, 12),
    )
    with pytest.raises(ValueError, match="timezone-aware"):
        runtime.run_once()


def test_start_restores_checkpoint_before_background_polling():
    bridge, store = FakeBridge(), FakeStore()
    runtime = MT5PollingRuntime(bridge, store, poll_interval_seconds=60)
    snapshot = runtime.start()
    try:
        assert bridge.restored == 1
        assert snapshot.thread_alive
    finally:
        assert runtime.stop(timeout=2)


def test_constructor_requires_checkpoint_restore_support():
    class IncompleteBridge:
        def poll_once(self, *, end):
            pass

        def save_checkpoint(self, store):
            pass

    with pytest.raises(TypeError, match="load_checkpoint"):
        MT5PollingRuntime(IncompleteBridge(), FakeStore())


def test_runtime_sqlite_restart_resumes_collector_and_decision_engine_together(tmp_path):
    store = MT5CheckpointStore(tmp_path / "runtime-restart.sqlite")
    first_bridge, _ = make_bridge([[
        quote(1796904009100), quote(1796904009200), quote(1796904009300),
    ]])
    first_times = iter([START + timedelta(seconds=10), START + timedelta(seconds=10, milliseconds=1)])
    first_runtime = MT5PollingRuntime(first_bridge, store, clock=lambda: next(first_times))
    first = first_runtime.run_once()
    assert len(first.decisions) == 3
    assert store.load(feed_id=first_bridge.collector.source.feed_id, symbol="XAUUSD") is not None

    resumed_bridge, resumed_collector = make_bridge([[
        quote(1796904009100), quote(1796904009200), quote(1796904009300),
        quote(1796904009400),
    ]])
    resumed_times = iter([START + timedelta(seconds=11), START + timedelta(seconds=11, milliseconds=1)])
    resumed_runtime = MT5PollingRuntime(resumed_bridge, store, clock=lambda: next(resumed_times))
    assert resumed_runtime.restore() is True
    resumed = resumed_runtime.run_once()

    assert len(resumed.decisions) == 1
    assert resumed.decisions[0].observed_at == datetime(
        2026, 12, 10, 12, 0, 9, 400000, tzinfo=UTC
    )
    assert resumed_collector.totals.successful_polls == 2
    assert resumed_runtime.snapshot().successful_polls == 1


def test_concurrent_start_calls_restore_once_and_create_one_worker():
    import threading
    import time

    class SlowRestoreBridge(FakeBridge):
        def load_checkpoint(self, store):
            time.sleep(0.03)
            return super().load_checkpoint(store)

    bridge = SlowRestoreBridge()
    runtime = MT5PollingRuntime(bridge, FakeStore(), poll_interval_seconds=60)
    barrier = threading.Barrier(3)
    snapshots = []

    def start_runtime():
        barrier.wait()
        snapshots.append(runtime.start())

    callers = [threading.Thread(target=start_runtime) for _ in range(2)]
    for caller in callers:
        caller.start()
    barrier.wait()
    for caller in callers:
        caller.join(2)
    try:
        assert all(not caller.is_alive() for caller in callers)
        assert bridge.restored == 1
        assert sum(snapshot.thread_alive for snapshot in snapshots) >= 1
        assert runtime.snapshot().thread_alive
    finally:
        assert runtime.stop(timeout=2)
