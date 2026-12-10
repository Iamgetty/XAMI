from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.data.bounded_quote_processor import BoundedQuoteProcessor, EventQueueFull
from app.data.one_second_aggregator import OneSecondAggregator
from app.data.quote_contract import NormalizedQuote

UTC = timezone.utc
START = datetime(2026, 1, 1, tzinfo=UTC)


def quote(index, *, provider="p-a", feed="gold"):
    received = START + timedelta(milliseconds=index)
    return NormalizedQuote(
        provider=provider,
        feed_id=feed,
        instrument="XAUUSD",
        source_timestamp=received,
        received_at=received,
        bid=Decimal("2000.10") + Decimal(index) / Decimal("1000"),
        ask=Decimal("2000.20") + Decimal(index) / Decimal("1000"),
    )


def test_capacity_is_hard_bound_and_full_queue_rejects_without_eviction():
    aggregator = OneSecondAggregator()
    processor = BoundedQuoteProcessor(aggregator, capacity=2)
    first, second, third = quote(1), quote(2), quote(3)

    processor.submit(first)
    processor.submit(second)
    with pytest.raises(EventQueueFull, match="remains in raw archive"):
        processor.submit(third)

    stats = processor.stats()
    assert stats.capacity == 2
    assert stats.pending == 2
    assert stats.accepted == 2
    assert stats.processed == 0
    assert stats.rejected_full == 1

    assert processor.process_one()
    assert processor.process_one()
    assert not processor.process_one()
    assert processor.stats().pending == 0
    assert processor.stats().processed == 2


def test_fifo_processing_preserves_each_feed_identity():
    aggregator = OneSecondAggregator()
    processor = BoundedQuoteProcessor(aggregator, capacity=4)
    processor.submit(quote(10, provider="p-a", feed="feed-a"))
    processor.submit(quote(11, provider="p-b", feed="feed-a"))
    processor.submit(quote(12, provider="p-a", feed="feed-b"))

    assert processor.drain(max_events=2) == 2
    assert processor.stats().pending == 1
    assert processor.drain() == 1
    assert processor.stats().processed == 3

    a = aggregator.snapshot(
        "p-a", "feed-a", START,
        created_at=START + timedelta(seconds=1),
    )
    b = aggregator.snapshot(
        "p-b", "feed-a", START,
        created_at=START + timedelta(seconds=1),
    )
    c = aggregator.snapshot(
        "p-a", "feed-b", START,
        created_at=START + timedelta(seconds=1),
    )
    assert (a.event_count, b.event_count, c.event_count) == (1, 1, 1)


def test_downstream_failure_keeps_head_pending_for_retry():
    class FailingAggregator:
        def ingest(self, _quote):
            raise RuntimeError("temporary downstream failure")

    processor = BoundedQuoteProcessor(FailingAggregator(), capacity=1)
    processor.submit(quote(1))
    with pytest.raises(RuntimeError, match="temporary downstream"):
        processor.process_one()
    assert processor.stats().pending == 1
    assert processor.stats().processed == 0


@pytest.mark.parametrize("capacity", [0, -1, True, 1.5])
def test_capacity_must_be_positive_integer(capacity):
    with pytest.raises(ValueError, match="positive integer"):
        BoundedQuoteProcessor(OneSecondAggregator(), capacity=capacity)


@pytest.mark.parametrize("limit", [-1, True, 1.5])
def test_drain_limit_must_be_non_negative_integer_or_none(limit):
    processor = BoundedQuoteProcessor(OneSecondAggregator(), capacity=2)
    with pytest.raises(ValueError, match="non-negative integer"):
        processor.drain(max_events=limit)


def test_empty_drain_is_zero():
    processor = BoundedQuoteProcessor(OneSecondAggregator(), capacity=2)
    assert processor.drain() == 0


def test_submit_remains_available_while_downstream_aggregation_is_blocked():
    from threading import Event, Thread

    entered = Event()
    release = Event()
    observed = []

    class BlockingAggregator:
        def ingest(self, item):
            observed.append(item)
            if len(observed) == 1:
                entered.set()
                assert release.wait(2)

    processor = BoundedQuoteProcessor(BlockingAggregator(), capacity=2)
    first, second = quote(1), quote(2)
    processor.submit(first)

    consumer = Thread(target=processor.process_one)
    consumer.start()
    assert entered.wait(2)

    # The first event remains pending while processing, so capacity is still
    # accounted for. A producer can nevertheless append behind it immediately.
    producer = Thread(target=lambda: processor.submit(second))
    producer.start()
    producer.join(1)
    assert not producer.is_alive()
    assert processor.stats().pending == 2
    assert processor.stats().accepted == 2

    release.set()
    consumer.join(2)
    assert not consumer.is_alive()
    assert processor.drain() == 1
    assert observed == [first, second]
    stats = processor.stats()
    assert stats.pending == 0
    assert stats.processed == 2


def test_concurrent_consumers_never_process_the_same_fifo_head_twice():
    from threading import Barrier, Lock, Thread

    observed = []
    observed_lock = Lock()
    barrier = Barrier(3)

    class RecordingAggregator:
        def ingest(self, item):
            with observed_lock:
                observed.append(item)

    processor = BoundedQuoteProcessor(RecordingAggregator(), capacity=4)
    items = [quote(i) for i in range(4)]
    for item in items:
        processor.submit(item)

    def consume():
        barrier.wait()
        processor.drain(max_events=2)

    threads = [Thread(target=consume), Thread(target=consume)]
    for thread in threads:
        thread.start()
    barrier.wait()
    for thread in threads:
        thread.join(2)
        assert not thread.is_alive()

    assert observed == items
    assert processor.stats().processed == 4
    assert processor.stats().pending == 0
