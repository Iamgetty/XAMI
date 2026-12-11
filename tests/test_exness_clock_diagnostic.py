from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.data.exness_clock_diagnostic import run_clock_diagnostic

UTC = timezone.utc
NOW = datetime(2026, 12, 11, 9, 0, 0, tzinfo=UTC)


class FakeMT5:
    def __init__(self, *, connected=True, tick=None):
        self.connected = connected
        self.info = SimpleNamespace(name="XAUUSDm")
        self.ticks = tick if isinstance(tick, list) else [tick or SimpleNamespace(time_msc=1796979600123)]
        self.tick_index = 0
        self.calls = []

    def initialize(self):
        self.calls.append(("initialize",))
        return True

    def terminal_info(self):
        self.calls.append(("terminal_info",))
        return SimpleNamespace(connected=self.connected)

    def symbol_info(self, symbol):
        self.calls.append(("symbol_info", symbol))
        return self.info

    def symbol_select(self, symbol, enabled):
        self.calls.append(("symbol_select", symbol, enabled))
        return True

    def symbol_info_tick(self, symbol):
        self.calls.append(("symbol_info_tick", symbol))
        tick = self.ticks[min(self.tick_index, len(self.ticks) - 1)]
        self.tick_index += 1
        return tick

    def shutdown(self):
        self.calls.append(("shutdown",))


def test_clock_diagnostic_brackets_calls_and_reports_offset_uncertainty():
    mt5 = FakeMT5()
    mono_values = iter([0, 1_000_000, 2_000_000, 3_000_000, 4_000_000, 5_000_000])
    sleeps = []
    result = run_clock_diagnostic(
        mt5, samples=3, interval_ms=25, wall_clock=lambda: NOW,
        monotonic_ns=lambda: next(mono_values), sleep=sleeps.append,
    )
    assert result["sample_count"] == 3
    assert result["summary"]["offset_median_ms"] == 123.0
    assert result["summary"]["request_duration_mean_ms"] == 1.0
    assert result["summary"]["distinct_source_timestamps"] == 1
    assert result["summary"]["repeated_source_timestamp_count"] == 2
    assert result["samples"][0]["offset_uncertainty_at_least_ms"] == 1.0
    assert sleeps == [0.025, 0.025]
    assert mt5.calls.count(("symbol_info_tick", "XAUUSDm")) == 3
    assert mt5.calls[-1] == ("shutdown",)
    assert "order_send" not in {call[0] for call in mt5.calls}


def test_clock_diagnostic_separates_first_seen_tick_offsets_from_repeated_tick_age():
    base_msc = 1796979600000
    mt5 = FakeMT5(tick=[
        SimpleNamespace(time_msc=base_msc + 123),
        SimpleNamespace(time_msc=base_msc + 123),
        SimpleNamespace(time_msc=base_msc + 623),
        SimpleNamespace(time_msc=base_msc + 623),
        SimpleNamespace(time_msc=base_msc + 1123),
    ])
    wall_values = iter([
        NOW + timedelta(milliseconds=ms)
        for ms in (0, 0, 250, 250, 500, 500, 750, 750, 1000, 1000)
    ])
    mono_values = iter([i * 100_000 for i in range(10)])
    result = run_clock_diagnostic(
        mt5, samples=5, interval_ms=250,
        wall_clock=lambda: next(wall_values),
        monotonic_ns=lambda: next(mono_values),
        sleep=lambda _: None,
    )

    summary = result["summary"]
    assert [row["observation_kind"] for row in result["samples"]] == [
        "new_source_timestamp", "repeated_latest_tick",
        "new_source_timestamp", "repeated_latest_tick",
        "new_source_timestamp",
    ]
    assert summary["distinct_source_timestamps"] == 3
    assert summary["repeated_source_timestamp_count"] == 2
    assert summary["all_sample_offset_range_ms"] == 250.0
    assert summary["first_seen_tick_offset_min_ms"] == 123.0
    assert summary["first_seen_tick_offset_median_ms"] == 123.0
    assert summary["first_seen_tick_offset_max_ms"] == 123.0
    assert summary["first_seen_tick_offset_range_ms"] == 0.0
    assert summary["first_to_last_distinct_tick_offset_change_ms"] == 0.0


@pytest.mark.parametrize("samples,interval", [(1, 100), (121, 100), (2, 9), (2, 5001)])
def test_clock_diagnostic_rejects_unbounded_parameters(samples, interval):
    mt5 = FakeMT5()
    with pytest.raises(ValueError):
        run_clock_diagnostic(mt5, samples=samples, interval_ms=interval)
    assert mt5.calls == []


def test_clock_diagnostic_fails_closed_when_disconnected_and_shuts_down():
    mt5 = FakeMT5(connected=False)
    with pytest.raises(RuntimeError, match="not connected"):
        run_clock_diagnostic(mt5)
    assert mt5.calls[-1] == ("shutdown",)


def test_clock_diagnostic_rejects_other_symbols_without_initializing():
    mt5 = FakeMT5()
    with pytest.raises(ValueError, match="restricted to XAUUSDm"):
        run_clock_diagnostic(mt5, symbol="XAUUSD")
    assert mt5.calls == []
