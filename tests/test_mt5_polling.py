from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.data.mt5_polling import MT5IncrementalTickCollector
from app.data.mt5_readonly import MT5ReadOnlyQuoteSource
from app.data.mt5_checkpoint import MT5CheckpointStore

UTC = timezone.utc
START = datetime(2026, 12, 10, 12, 0, 0, tzinfo=UTC)


def tick(ms, bid=4200.10, ask=4200.20):
    return SimpleNamespace(time_msc=ms, bid=bid, ask=ask)


class ScriptedMT5:
    COPY_TICKS_ALL = 0

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def symbol_info(self, symbol):
        return SimpleNamespace(name=symbol)

    def symbol_select(self, symbol, enable):
        return True

    def copy_ticks_range(self, symbol, start, end, flags):
        self.calls.append((start, end))
        if not self.responses:
            return []
        return self.responses.pop(0)


def collector(responses, *, overlap=timedelta(seconds=5), max_ticks=100_000, monotonic=None):
    mt5 = ScriptedMT5(responses)
    source = MT5ReadOnlyQuoteSource(mt5, clock=lambda: START + timedelta(seconds=20))
    if monotonic is None:
        monotonic = iter([100, 250]).__next__
    return MT5IncrementalTickCollector(
        source, start=START, overlap=overlap, max_ticks=max_ticks, monotonic_ns=monotonic
    ), mt5


def test_first_poll_emits_all_rows_sets_cursor_and_metrics():
    c, mt5 = collector([[tick(1796904009100), tick(1796904009200)]])
    end = START + timedelta(seconds=10)
    result = c.poll_once(end=end)
    assert len(result) == 2
    assert c.latest_source_timestamp == datetime(2026, 12, 10, 12, 0, 9, 200000, tzinfo=UTC)
    assert mt5.calls[0] == (START, end)
    assert c.last_metrics.fetched_count == 2
    assert c.last_metrics.emitted_count == 2
    assert c.last_metrics.overlap_suppressed_count == 0
    assert c.last_metrics.query_duration_ns == 150
    assert c.last_metrics.largest_observed_tick_gap == timedelta(milliseconds=100)


def test_overlapping_poll_suppresses_old_rows_and_emits_new_row():
    a, b = tick(1796904009100), tick(1796904009200)
    times = iter([0, 10, 20, 40])
    c, mt5 = collector([[a, b], [a, b, tick(1796904009300)]], monotonic=times.__next__)
    c.poll_once(end=START + timedelta(seconds=10))
    result = c.poll_once(end=START + timedelta(seconds=11))
    assert len(result) == 1
    assert result[0].source_timestamp == datetime(2026, 12, 10, 12, 0, 9, 300000, tzinfo=UTC)
    assert mt5.calls[1][0] == START + timedelta(seconds=5)
    assert c.last_metrics.fetched_count == 3
    assert c.last_metrics.emitted_count == 1
    assert c.last_metrics.overlap_suppressed_count == 2


def test_preserves_identical_events_with_same_timestamp_within_batch():
    repeated = tick(1796904009100)
    times = iter([0, 1, 2, 3])
    c, _ = collector([[repeated, repeated], [repeated, repeated, repeated]], monotonic=times.__next__)
    first = c.poll_once(end=START + timedelta(seconds=10))
    second = c.poll_once(end=START + timedelta(seconds=11))
    assert len(first) == 2
    assert len(second) == 1


def test_recovers_late_tick_inside_overlap_horizon():
    early, late = tick(1796904009100), tick(1796904009150, 4200.11, 4200.21)
    times = iter([0, 1, 2, 3])
    c, _ = collector([[early], [early, late]], monotonic=times.__next__)
    c.poll_once(end=START + timedelta(seconds=10))
    recovered = c.poll_once(end=START + timedelta(seconds=11))
    assert len(recovered) == 1
    assert recovered[0].bid == Decimal('4200.11')


def test_empty_first_poll_advances_query_anchor_and_can_recover_within_overlap():
    times = iter([0, 1, 2, 3])
    c, mt5 = collector([[], [tick(1796904009100)]], monotonic=times.__next__)
    c.poll_once(end=START + timedelta(seconds=10))
    c.poll_once(end=START + timedelta(seconds=11))
    assert mt5.calls[1][0] == START + timedelta(seconds=5)


def test_rejects_naive_start_and_nonpositive_overlap():
    with pytest.raises(ValueError, match="start must be timezone-aware"):
        MT5IncrementalTickCollector(
            MT5ReadOnlyQuoteSource(ScriptedMT5([])), start=datetime(2026, 12, 10)
        )
    with pytest.raises(ValueError, match="overlap"):
        MT5IncrementalTickCollector(
            MT5ReadOnlyQuoteSource(ScriptedMT5([])), start=START, overlap=timedelta(0)
        )


def test_rejects_backwards_poll_end():
    c, _ = collector([[], []])
    c.poll_once(end=START + timedelta(seconds=10))
    with pytest.raises(ValueError, match="must not move backwards"):
        c.poll_once(end=START + timedelta(seconds=9))


def test_history_adapter_filters_ticks_outside_exact_poll_window():
    c, _ = collector([[tick(1796903999000)]])
    result = c.poll_once(end=START + timedelta(seconds=10))
    assert result == ()
    assert c.totals.successful_polls == 1


def test_splits_capped_history_ranges_and_emits_all_rows_in_order():
    class RangeMT5:
        COPY_TICKS_ALL = 0

        def __init__(self):
            self.rows = [
                tick(1796904001000),
                tick(1796904005000),
                tick(1796904009000),
            ]
            self.ranges = []

        def symbol_info(self, symbol):
            return SimpleNamespace(name=symbol)

        def symbol_select(self, symbol, enabled):
            return True

        def copy_ticks_range(self, symbol, start, end, flags):
            self.ranges.append((start, end))
            selected = [
                row for row in self.rows
                if start <= datetime.fromtimestamp(row.time_msc / 1000, tz=UTC) <= end
            ]
            if len(selected) > 2:
                raise RuntimeError("MT5 returned 3 ticks, exceeding max_ticks=2; request a smaller interval")
            return selected

    mt5 = RangeMT5()
    source = MT5ReadOnlyQuoteSource(mt5, clock=lambda: START + timedelta(seconds=20))
    times = iter([0, 10])
    c = MT5IncrementalTickCollector(
        source, start=START, max_ticks=2, monotonic_ns=times.__next__
    )
    result = c.poll_once(end=START + timedelta(seconds=10))

    assert [row.source_timestamp for row in result] == [
        datetime(2026, 12, 10, 12, 0, 1, tzinfo=UTC),
        datetime(2026, 12, 10, 12, 0, 5, tzinfo=UTC),
        datetime(2026, 12, 10, 12, 0, 9, tzinfo=UTC),
    ]
    assert len(mt5.ranges) > 1
    assert c.totals.successful_polls == 1
    assert c.totals.emitted_count == 3


def test_unsplittable_capped_history_range_fails_without_advancing_cursor():
    repeated = tick(1796904000000)
    c, _ = collector([[repeated, repeated]], max_ticks=1)
    with pytest.raises(RuntimeError, match="cannot be safely split"):
        c.poll_once(end=START + timedelta(milliseconds=1))
    assert c.last_poll_end is None
    assert c.last_metrics is None
    assert c.totals.failed_polls == 1


def test_never_calls_trade_methods():
    c, mt5 = collector([[tick(1796904009100)]])
    c.poll_once(end=START + timedelta(seconds=10))
    assert mt5.calls


def test_cumulative_collection_totals_are_constant_memory_and_aggregate_successful_polls():
    a, b = tick(1796904009100), tick(1796904009200)
    times = iter([0, 5, 10, 30])
    c, _ = collector([[a, b], [a, b, tick(1796904009300)]], monotonic=times.__next__)
    c.poll_once(end=START + timedelta(seconds=10))
    c.poll_once(end=START + timedelta(seconds=11))
    totals = c.totals
    assert totals.successful_polls == 2
    assert totals.fetched_count == 5
    assert totals.emitted_count == 3
    assert totals.overlap_suppressed_count == 2
    assert totals.total_query_duration_ns == 25
    assert totals.max_query_duration_ns == 20
    assert totals.largest_observed_tick_gap == timedelta(milliseconds=100)



def test_largest_observed_gap_includes_gap_across_poll_boundaries():
    first = tick(1796904009100)
    later = tick(1796904010500)
    times = iter([0, 10, 20, 40])
    c, _ = collector([[first], [first, later]], monotonic=times.__next__)

    c.poll_once(end=START + timedelta(seconds=10))
    c.poll_once(end=START + timedelta(seconds=11))

    expected = timedelta(milliseconds=1400)
    assert c.last_metrics.largest_observed_tick_gap == expected
    assert c.totals.largest_observed_tick_gap == expected


def test_failed_poll_is_counted_without_advancing_successful_collection_state():
    class BrokenMT5(ScriptedMT5):
        def copy_ticks_range(self, symbol, start, end, flags):
            raise RuntimeError("terminal history synchronization failed")

    mt5 = BrokenMT5([])
    source = MT5ReadOnlyQuoteSource(mt5, clock=lambda: START + timedelta(seconds=20))
    times = iter([0, 10])
    c = MT5IncrementalTickCollector(
        source, start=START, monotonic_ns=times.__next__
    )
    with pytest.raises(RuntimeError, match="synchronization failed"):
        c.poll_once(end=START + timedelta(seconds=10))
    assert c.last_poll_end is None
    assert c.last_metrics is None
    assert c.totals.successful_polls == 0
    assert c.totals.failed_polls == 1
    assert c.totals.last_failure_type == "RuntimeError"
    assert "synchronization failed" in c.totals.last_failure_message


def test_full_batch_failure_is_counted_but_not_as_success():
    c, _ = collector(
        [[tick(1796904009100), tick(1796904009200)]],
        max_ticks=2,
    )
    with pytest.raises(RuntimeError, match="interval may be truncated"):
        c.poll_once(end=START + timedelta(seconds=10))
    assert c.totals.failed_polls == 1
    assert c.totals.successful_polls == 0



def test_successful_poll_preserves_prior_failure_totals():
    class FailOnceMT5(ScriptedMT5):
        def __init__(self):
            super().__init__([[tick(1796904009100)]])
            self.fail = True

        def copy_ticks_range(self, symbol, start, end, flags):
            if self.fail:
                self.fail = False
                raise RuntimeError("temporary terminal synchronization failure")
            return super().copy_ticks_range(symbol, start, end, flags)

    mt5 = FailOnceMT5()
    source = MT5ReadOnlyQuoteSource(mt5, clock=lambda: START + timedelta(seconds=20))
    times = iter([0, 1, 2, 3])
    c = MT5IncrementalTickCollector(source, start=START, monotonic_ns=times.__next__)
    with pytest.raises(RuntimeError, match="temporary terminal"):
        c.poll_once(end=START + timedelta(seconds=10))
    c.poll_once(end=START + timedelta(seconds=10))
    assert c.totals.failed_polls == 1
    assert c.totals.successful_polls == 1
    assert c.totals.last_failure_type == "RuntimeError"


def test_checkpoint_store_restores_overlap_deduplication_and_cumulative_totals(tmp_path):
    store = MT5CheckpointStore(tmp_path / "mt5-checkpoints.sqlite")
    first, _ = collector([[tick(1796904009100), tick(1796904009200)]])
    first.poll_once(end=START + timedelta(seconds=10))
    first.save_checkpoint(store)

    resumed, mt5 = collector([[
        tick(1796904009100), tick(1796904009200), tick(1796904009300)
    ]])
    assert resumed.load_checkpoint(store) is True
    assert resumed.last_poll_end == START + timedelta(seconds=10)
    assert resumed.totals.successful_polls == 1
    emitted = resumed.poll_once(end=START + timedelta(seconds=11))
    assert len(emitted) == 1
    assert emitted[0].source_timestamp == datetime(
        2026, 12, 10, 12, 0, 9, 300000, tzinfo=UTC
    )
    assert resumed.totals.successful_polls == 2
    assert resumed.totals.emitted_count == 3
    assert mt5.calls[0][0] == START + timedelta(seconds=5)


def test_checkpoint_rejects_feed_or_configuration_mismatch(tmp_path):
    store = MT5CheckpointStore(tmp_path / "mt5-checkpoints.sqlite")
    first, _ = collector([[]])
    first.poll_once(end=START + timedelta(seconds=10))
    first.save_checkpoint(store)

    other_mt5 = ScriptedMT5([])
    other_source = MT5ReadOnlyQuoteSource(other_mt5, feed_id="different-feed")
    other = MT5IncrementalTickCollector(other_source, start=START)
    with pytest.raises(ValueError, match="configuration mismatch"):
        other.restore_checkpoint(first.checkpoint_state())


def test_checkpoint_restore_only_allowed_before_collector_has_polled(tmp_path):
    store = MT5CheckpointStore(tmp_path / "mt5-checkpoints.sqlite")
    c, _ = collector([[]])
    c.poll_once(end=START + timedelta(seconds=10))
    c.save_checkpoint(store)
    with pytest.raises(RuntimeError, match="fresh collector"):
        c.load_checkpoint(store)


def test_checkpoint_store_is_scoped_to_feed_and_xauusd(tmp_path):
    store = MT5CheckpointStore(tmp_path / "mt5-checkpoints.sqlite")
    store.save(feed_id="exness-mt5", symbol="XAUUSD", state={"version": 1})
    assert store.load(feed_id="exness-mt5", symbol="XAUUSD") == {"version": 1}
    assert store.load(feed_id="other-feed", symbol="XAUUSD") is None
    with pytest.raises(ValueError, match="exact XAUUSD"):
        store.save(feed_id="exness-mt5", symbol="XAUUSDm", state={})


def test_checkpoint_rejects_naive_fingerprint_timestamp():
    c, _ = collector([[]])
    state = c.checkpoint_state()
    state["last_poll_end"] = (START + timedelta(seconds=10)).isoformat()
    state["latest_source_timestamp"] = (START + timedelta(seconds=9)).isoformat()
    state["totals"]["successful_polls"] = 1
    state["emitted_counts"] = [["2026-12-10T12:00:09", "4200.10", "4200.20", 1]]
    state["totals"]["fetched_count"] = 1
    state["totals"]["emitted_count"] = 1
    with pytest.raises(ValueError, match="timezone-aware"):
        c.restore_checkpoint(state)


def test_checkpoint_rejects_nonfinite_or_crossed_fingerprint_prices():
    c, _ = collector([[]])
    state = c.checkpoint_state()
    state["last_poll_end"] = (START + timedelta(seconds=10)).isoformat()
    state["latest_source_timestamp"] = (START + timedelta(seconds=9)).isoformat()
    state["totals"]["successful_polls"] = 1
    state["emitted_counts"] = [[(START + timedelta(seconds=9)).isoformat(), "NaN", "4200.20", 1]]
    state["totals"]["fetched_count"] = 1
    state["totals"]["emitted_count"] = 1
    with pytest.raises(ValueError, match="finite positive bid/ask"):
        c.restore_checkpoint(state)


def test_checkpoint_rejects_inconsistent_collection_counters():
    c, _ = collector([[]])
    state = c.checkpoint_state()
    state["last_poll_end"] = (START + timedelta(seconds=10)).isoformat()
    state["totals"]["successful_polls"] = 1
    state["totals"]["fetched_count"] = 3
    state["totals"]["emitted_count"] = 1
    state["totals"]["overlap_suppressed_count"] = 1
    with pytest.raises(ValueError, match="fetched/emitted counters"):
        c.restore_checkpoint(state)


def test_checkpoint_rejects_latest_source_timestamp_after_poll_cursor():
    c, _ = collector([[]])
    state = c.checkpoint_state()
    state["last_poll_end"] = (START + timedelta(seconds=10)).isoformat()
    state["latest_source_timestamp"] = (START + timedelta(seconds=11)).isoformat()
    state["totals"]["successful_polls"] = 1
    with pytest.raises(ValueError, match="exceeds poll cursor"):
        c.restore_checkpoint(state)
