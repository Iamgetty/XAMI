from datetime import datetime, timedelta, timezone
from decimal import Decimal
from threading import Event
from time import sleep

import pytest

from app.data.bounded_quote_processor import BoundedQuoteProcessor
from app.data.one_second_aggregator import OneSecondAggregator
from app.data.quote_contract import NormalizedQuote
from app.data.stream_worker import SupervisedQuoteWorker, WorkerState

UTC = timezone.utc
START = datetime(2026, 5, 1, tzinfo=UTC)


def quote(index):
    received = START + timedelta(milliseconds=index)
    return NormalizedQuote(
        provider="broker-a",
        feed_id="spot-gold",
        instrument="XAUUSD",
        source_timestamp=received,
        received_at=received,
        bid=Decimal("2000.10"),
        ask=Decimal("2000.20"),
    )


def test_worker_processes_new_submissions_and_stops_cleanly():
    aggregator = OneSecondAggregator()
    processor = BoundedQuoteProcessor(aggregator, capacity=10)
    worker = SupervisedQuoteWorker(
        processor, batch_size=2, idle_wait_seconds=0.5
    )
    worker.start()
    with pytest.raises(RuntimeError, match="already running"):
        worker.start()

    processor.submit(quote(1))
    processor.submit(quote(2))
    assert worker.stop(drain=True, timeout=2)
    state = worker.snapshot()
    assert state.state is WorkerState.STOPPED
    assert not state.thread_alive
    assert state.processed_events == 2
    assert processor.stats().pending == 0


def test_worker_graceful_shutdown_drains_in_bounded_batches():
    aggregator = OneSecondAggregator()
    processor = BoundedQuoteProcessor(aggregator, capacity=20)
    worker = SupervisedQuoteWorker(
        processor, batch_size=2, idle_wait_seconds=0.5
    )
    for index in range(5):
        processor.submit(quote(index))
    worker.start()

    assert worker.stop(drain=True, timeout=2)
    snapshot = worker.snapshot()
    assert snapshot.state is WorkerState.STOPPED
    assert snapshot.processed_events == 5
    assert snapshot.batches >= 3
    assert processor.stats().pending == 0


def test_stop_without_drain_preserves_pending_work_for_restart():
    underlying = BoundedQuoteProcessor(OneSecondAggregator(), capacity=10)
    entered_wait = Event()
    release_wait = Event()

    class GatedProcessor:
        def submit(self, item):
            underlying.submit(item)

        def stats(self):
            return underlying.stats()

        def drain(self, *, max_events=None):
            return underlying.drain(max_events=max_events)

        def wait_for_pending(self, timeout=None):
            release_wait.clear()
            entered_wait.set()
            release_wait.wait(timeout=timeout)
            return underlying.wait_for_pending(timeout=0)

        def wake(self):
            release_wait.set()
            underlying.wake()

    processor = GatedProcessor()
    processor.submit(quote(1))
    worker = SupervisedQuoteWorker(processor, idle_wait_seconds=0.5)
    worker.start()

    assert entered_wait.wait(2)
    assert worker.stop(drain=False, timeout=2)
    assert worker.snapshot().state is WorkerState.STOPPED
    assert processor.stats().pending == 1

    worker.start()
    assert worker.stop(drain=True, timeout=2)
    assert worker.snapshot().processed_events == 1
    assert processor.stats().pending == 0


def test_downstream_failure_marks_worker_failed_and_keeps_queue_head():
    failed = Event()

    class FailingAggregator:
        def ingest(self, _quote):
            failed.set()
            raise RuntimeError("injected downstream fault")

    processor = BoundedQuoteProcessor(FailingAggregator(), capacity=2)
    processor.submit(quote(1))
    worker = SupervisedQuoteWorker(processor, idle_wait_seconds=0.5)
    worker.start()

    assert failed.wait(2)
    # The worker records the exception before the test inspects its snapshot.
    for _ in range(100):
        if worker.snapshot().state is WorkerState.FAILED:
            break
        sleep(0.001)
    state = worker.snapshot()
    assert state.state is WorkerState.FAILED
    assert "injected downstream fault" in state.last_error
    assert processor.stats().pending == 1
    assert processor.stats().processed == 0


def test_idle_worker_can_be_stopped_without_waiting_for_poll_timeout():
    processor = BoundedQuoteProcessor(OneSecondAggregator(), capacity=2)
    worker = SupervisedQuoteWorker(processor, idle_wait_seconds=30)
    worker.start()
    assert worker.stop(drain=True, timeout=2)
    assert worker.snapshot().state is WorkerState.STOPPED


@pytest.mark.parametrize("batch_size", [0, -1, True, 1.5])
def test_worker_rejects_invalid_batch_size(batch_size):
    with pytest.raises(ValueError, match="positive integer"):
        SupervisedQuoteWorker(
            BoundedQuoteProcessor(OneSecondAggregator()),
            batch_size=batch_size,
        )


@pytest.mark.parametrize("idle_wait", [0, -1, -0.1])
def test_worker_rejects_non_positive_idle_wait(idle_wait):
    with pytest.raises(ValueError, match="positive"):
        SupervisedQuoteWorker(
            BoundedQuoteProcessor(OneSecondAggregator()),
            idle_wait_seconds=idle_wait,
        )
