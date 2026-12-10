from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.data.quote_contract import NormalizedQuote
from app.data.one_second_aggregator import OneSecondAggregator

UTC = timezone.utc
START = datetime(2026, 1, 1, tzinfo=UTC)


def quote(*, provider="p-a", feed="f-1", second=0, micros=100_000,
          bid="2000.10", ask="2000.20", source_offset_ms=0, sequence=None):
    received = START + timedelta(seconds=second, microseconds=micros)
    source = received - timedelta(milliseconds=source_offset_ms)
    return NormalizedQuote(
        provider=provider, feed_id=feed, instrument="XAUUSD",
        source_timestamp=source, received_at=received,
        bid=bid, ask=ask, sequence_id=sequence,
    )


def snapshot(agg, *, provider="p-a", feed="f-1", second=0, created_second=1,
             stale_after=timedelta(seconds=2)):
    return agg.snapshot(
        provider, feed, START + timedelta(seconds=second),
        created_at=START + timedelta(seconds=created_second),
        stale_after=stale_after,
    )


def test_aggregates_multiple_quotes_in_same_second_with_decimal_math():
    agg = OneSecondAggregator()
    agg.ingest(quote(micros=100_000, bid="2000.10", ask="2000.20", sequence="1"))
    agg.ingest(quote(micros=700_000, bid="2000.30", ask="2000.50", sequence="2"))
    result = snapshot(agg)
    assert result.status == "OK"
    assert result.event_count == 2
    assert result.first_bid == Decimal("2000.10")
    assert result.last_bid == Decimal("2000.30")
    assert result.bid_high == Decimal("2000.30")
    assert result.ask_low == Decimal("2000.20")
    assert result.last_midpoint == Decimal("2000.40")
    assert result.spread_mean == Decimal("0.15")
    assert result.sequence_ids == ("1", "2")


def test_empty_second_is_explicit_and_never_forward_filled():
    agg = OneSecondAggregator()
    agg.ingest(quote(second=0))
    result = snapshot(agg, second=1, created_second=2)
    assert result.status == "EMPTY"
    assert result.event_count == 0
    assert result.last_bid is None
    assert "no_events_in_interval" in result.flags


def test_stale_feed_is_flagged_even_when_interval_has_events():
    agg = OneSecondAggregator()
    agg.ingest(quote(second=0))
    result = snapshot(agg, created_second=10, stale_after=timedelta(seconds=2))
    assert result.status == "STALE"
    assert result.stale
    assert "feed_stale" in result.flags


def test_fresh_interval_is_not_stale_at_threshold():
    agg = OneSecondAggregator()
    agg.ingest(quote(second=0))
    result = snapshot(agg, created_second=2, stale_after=timedelta(seconds=2))
    assert result.status == "OK"
    assert not result.stale


def test_provider_and_feed_streams_are_isolated():
    agg = OneSecondAggregator()
    agg.ingest(quote(provider="p-a", feed="f-1"))
    agg.ingest(quote(provider="p-b", feed="f-1", bid="2010", ask="2011"))
    a = snapshot(agg, provider="p-a")
    b = snapshot(agg, provider="p-b")
    assert a.last_bid == Decimal("2000.10")
    assert b.last_bid == Decimal("2010")
    assert a.event_count == b.event_count == 1


def test_out_of_order_source_timestamp_is_flagged():
    agg = OneSecondAggregator()
    agg.ingest(quote(micros=100_000, source_offset_ms=0, sequence="1"))
    agg.ingest(quote(micros=200_000, source_offset_ms=500, sequence="2"))
    result = snapshot(agg)
    assert "out_of_order_source_timestamp" in result.flags


def test_duplicate_sequence_id_is_flagged_not_silently_removed():
    agg = OneSecondAggregator()
    agg.ingest(quote(micros=100_000, sequence="same"))
    agg.ingest(quote(micros=200_000, sequence="same"))
    result = snapshot(agg)
    assert result.event_count == 2
    assert "duplicate_sequence_id" in result.flags


def test_receive_timestamp_out_of_order_is_flagged():
    agg = OneSecondAggregator()
    agg.ingest(quote(micros=300_000, sequence="1"))
    agg.ingest(quote(micros=200_000, sequence="2"))
    result = snapshot(agg)
    assert "out_of_order_receive_timestamp" in result.flags


def test_negative_delivery_latency_flags_clock_skew():
    agg = OneSecondAggregator()
    agg.ingest(quote(source_offset_ms=-50))
    result = snapshot(agg)
    assert "negative_delivery_latency_clock_skew" in result.flags


def test_requires_receive_timestamp():
    agg = OneSecondAggregator()
    item = quote()
    item = NormalizedQuote(
        provider=item.provider, feed_id=item.feed_id, instrument=item.instrument,
        source_timestamp=item.source_timestamp, bid=item.bid, ask=item.ask,
    )
    with pytest.raises(ValueError, match="received_at is required"):
        agg.ingest(item)


def test_interval_alignment_and_closure_are_validated():
    agg = OneSecondAggregator()
    with pytest.raises(ValueError, match="whole UTC second"):
        agg.snapshot("p-a", "f-1", START + timedelta(microseconds=1),
                     created_at=START + timedelta(seconds=1))
    with pytest.raises(ValueError, match="after its interval"):
        agg.snapshot("p-a", "f-1", START,
                     created_at=START + timedelta(milliseconds=999))


def test_invalid_stale_threshold_is_rejected():
    agg = OneSecondAggregator()
    with pytest.raises(ValueError, match="stale_after must be positive"):
        agg.snapshot("p-a", "f-1", START,
                     created_at=START + timedelta(seconds=1),
                     stale_after=timedelta(0))


def test_replay_snapshot_ignores_quotes_received_after_snapshot_time():
    agg = OneSecondAggregator()
    agg.ingest(quote(second=0, sequence="early"))
    agg.ingest(quote(second=5, sequence="future"))
    result = agg.snapshot(
        "p-a", "f-1", START,
        created_at=START + timedelta(seconds=1),
        stale_after=timedelta(seconds=2),
    )
    assert result.status == "OK"
    assert result.last_received_at == START + timedelta(microseconds=100_000)



def test_retention_prunes_old_buckets_and_reports_incomplete_not_empty():
    agg = OneSecondAggregator(retention=timedelta(seconds=2))
    agg.ingest(quote(second=0, sequence="old"))
    agg.ingest(quote(second=4, sequence="new"))

    expired = snapshot(agg, second=0, created_second=5)
    assert expired.status == "INCOMPLETE"
    assert expired.event_count == 0
    assert "retention_window_expired" in expired.flags

    current = snapshot(agg, second=4, created_second=5)
    assert current.status == "OK"
    assert current.event_count == 1
    assert current.last_bid == Decimal("2000.10")


def test_per_feed_event_budget_rejects_without_dropping_existing_events():
    from app.data.one_second_aggregator import AggregatorCapacityError

    agg = OneSecondAggregator(max_events_per_feed=1)
    agg.ingest(quote(sequence="first"))
    with pytest.raises(AggregatorCapacityError, match="no quote was discarded"):
        agg.ingest(quote(micros=200_000, sequence="second"))

    current = snapshot(agg)
    assert current.event_count == 1
    assert current.sequence_ids == ("first",)


def test_old_out_of_order_quote_is_rejected_after_retention_cutoff():
    from app.data.one_second_aggregator import QuoteOutsideRetentionWindow

    agg = OneSecondAggregator(retention=timedelta(seconds=2))
    agg.ingest(quote(second=5))
    with pytest.raises(QuoteOutsideRetentionWindow, match="raw archive"):
        agg.ingest(quote(second=0, sequence="too-old"))


def test_sequence_id_history_is_bounded_and_truncation_is_visible():
    agg = OneSecondAggregator(max_sequence_ids_per_feed=1)
    agg.ingest(quote(sequence="first"))
    agg.ingest(quote(micros=200_000, sequence="second"))
    result = snapshot(agg)
    assert "sequence_history_truncated" in result.flags
    assert result.sequence_ids == ("first", "second")


@pytest.mark.parametrize("kwargs", [
    {"retention": timedelta(0)},
    {"max_events_per_feed": 0},
    {"max_events_per_feed": True},
    {"max_sequence_ids_per_feed": -1},
])
def test_invalid_retention_and_capacity_settings_are_rejected(kwargs):
    with pytest.raises(ValueError):
        OneSecondAggregator(**kwargs)
