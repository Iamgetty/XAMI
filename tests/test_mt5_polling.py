from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.data.mt5_polling import MT5IncrementalTickCollector
from app.data.mt5_readonly import MT5ReadOnlyQuoteSource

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


def collector(responses, *, overlap=timedelta(seconds=5)):
    mt5 = ScriptedMT5(responses)
    source = MT5ReadOnlyQuoteSource(mt5, clock=lambda: START + timedelta(seconds=20))
    return MT5IncrementalTickCollector(source, start=START, overlap=overlap), mt5


def test_first_poll_emits_all_rows_and_sets_cursor():
    c, mt5 = collector([[tick(1796904000100), tick(1796904000200)]])
    end = START + timedelta(seconds=10)
    result = c.poll_once(end=end)
    assert len(result) == 2
    assert c.latest_source_timestamp == datetime(2026, 12, 10, 12, 0, 0, 200000, tzinfo=UTC)
    assert mt5.calls[0] == (START, end)


def test_overlapping_poll_suppresses_old_rows_and_emits_new_row():
    a, b = tick(1796904000100), tick(1796904000200)
    c, mt5 = collector([[a, b], [a, b, tick(1796904000300)]])
    c.poll_once(end=START + timedelta(seconds=10))
    result = c.poll_once(end=START + timedelta(seconds=11))
    assert len(result) == 1
    assert result[0].source_timestamp == datetime(2026, 12, 10, 12, 0, 0, 300000, tzinfo=UTC)
    assert mt5.calls[1][0] == START + timedelta(seconds=5)


def test_preserves_identical_events_with_same_timestamp_within_batch():
    repeated = tick(1796904000100)
    c, _ = collector([[repeated, repeated], [repeated, repeated, repeated]])
    first = c.poll_once(end=START + timedelta(seconds=10))
    second = c.poll_once(end=START + timedelta(seconds=11))
    assert len(first) == 2
    assert len(second) == 1


def test_recovers_late_tick_inside_overlap_horizon():
    early, late = tick(1796904000100), tick(1796904000150, 4200.11, 4200.21)
    c, _ = collector([[early], [early, late]])
    c.poll_once(end=START + timedelta(seconds=10))
    recovered = c.poll_once(end=START + timedelta(seconds=11))
    assert len(recovered) == 1
    assert recovered[0].bid == 4200.11


def test_empty_first_poll_advances_query_anchor_and_can_recover_within_overlap():
    c, mt5 = collector([[], [tick(1796904000100)]])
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


def test_rejects_ticks_outside_requested_window():
    c, _ = collector([[tick(1796903999000)]])
    with pytest.raises(RuntimeError, match="outside the requested"):
        c.poll_once(end=START + timedelta(seconds=10))


def test_never_calls_trade_methods():
    c, mt5 = collector([[tick(1796904000100)]])
    c.poll_once(end=START + timedelta(seconds=10))
    assert mt5.calls
