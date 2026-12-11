from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.data.exness_clock_diagnostic import run_clock_diagnostic

UTC = timezone.utc
NOW = datetime(2026, 12, 11, 9, 0, 0, tzinfo=UTC)


class FakeMT5:
    def __init__(self, *, connected=True, tick=None):
        self.connected = connected
        self.info = SimpleNamespace(name="XAUUSDm")
        self.tick = tick or SimpleNamespace(time_msc=1796979600123)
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
        return self.tick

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
