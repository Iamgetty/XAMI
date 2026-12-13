from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from app.data.exness_collection_diagnostic import run_collection_diagnostic

UTC = timezone.utc


class FakeMT5:
    COPY_TICKS_ALL = 0

    def __init__(self, responses, latest):
        self.responses = list(responses)
        self.latest = list(latest)
        self.calls = []

    def initialize(self):
        self.calls.append(("initialize",))
        return True

    def terminal_info(self):
        return SimpleNamespace(connected=True)

    def symbol_info(self, symbol):
        return SimpleNamespace(
            name=symbol, digits=2, point=0.01, trade_contract_size=100.0,
            trade_tick_size=0.01, trade_tick_value=1.0,
            trade_tick_value_profit=1.0, trade_tick_value_loss=1.0,
            volume_min=0.01, volume_max=200.0, volume_step=0.01,
            trade_mode=4, currency_base="XAU", currency_profit="USD",
            currency_margin="USD", trade_stops_level=0, trade_freeze_level=0,
        )

    def symbol_select(self, symbol, enabled):
        return True

    def symbol_info_tick(self, symbol):
        self.calls.append(("symbol_info_tick", symbol))
        return self.latest.pop(0)

    def copy_ticks_range(self, symbol, start, end, flags):
        self.calls.append(("copy_ticks_range", symbol, start, end, flags))
        return self.responses.pop(0)

    def shutdown(self):
        self.calls.append(("shutdown",))


def tick(ms, bid="4200.10", ask="4200.20"):
    return SimpleNamespace(time_msc=ms, bid=bid, ask=ask)


def test_collection_diagnostic_measures_overlap_and_late_arrival_without_persistence():
    base = 1796904000000
    mt5 = FakeMT5(
        responses=[
            [tick(base + 100), tick(base + 200)],
            [tick(base + 100), tick(base + 200), tick(base + 300)],
            [tick(base + 100), tick(base + 200), tick(base + 250),
             tick(base + 300), tick(base + 400)],
        ],
        latest=[
            tick(base + 100),  # initial anchor
            tick(base + 200),
            tick(base + 300),
            tick(base + 400),
        ],
    )
    monotonic = iter([0, 1_000_000, 2_000_000, 4_000_000, 5_000_000, 8_000_000])
    sleeps = []
    result = run_collection_diagnostic(
        mt5, samples=3, interval_ms=250, overlap_seconds=5,
        monotonic_ns=lambda: next(monotonic), sleep=sleeps.append,
    )

    # The first poll must query the full configured lookback, not a 1 ms slice.
    history_calls = [call for call in mt5.calls if call[0] == "copy_ticks_range"]
    assert history_calls[0][2] == datetime.fromtimestamp((base + 100 - 5_000) / 1000, tz=UTC)
    assert history_calls[0][3] == datetime.fromtimestamp((base + 201) / 1000, tz=UTC)

    summary = result["summary"]
    assert summary["fetched_rows"] == 10
    assert summary["newly_observed_rows"] == 5
    assert summary["overlap_suppressed_rows"] == 5
    assert summary["late_arrivals_within_overlap"] == 1
    assert summary["distinct_source_timestamps"] == 5
    assert summary["largest_gap_between_observed_timestamps_ms"] == 100
    assert summary["query_duration_min_ms"] == 1.0
    assert summary["query_duration_median_ms"] == 2.0
    assert summary["query_duration_max_ms"] == 3.0
    assert sleeps == [0.25, 0.25]
    assert mt5.calls[-1] == ("shutdown",)
    assert "order_send" not in {call[0] for call in mt5.calls}
    assert result["persistence"].startswith("none")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"samples": 1},
        {"samples": 121},
        {"interval_ms": 99},
        {"interval_ms": 5001},
        {"overlap_seconds": 0},
        {"overlap_seconds": 31},
        {"symbol": "XAUUSD"},
    ],
)
def test_collection_diagnostic_rejects_unbounded_or_wrong_parameters(kwargs):
    mt5 = FakeMT5([], [])
    with pytest.raises(ValueError):
        run_collection_diagnostic(mt5, **kwargs)
    assert mt5.calls == []


def test_collection_diagnostic_fails_closed_and_shuts_down_on_invalid_history_quote():
    base = 1796904000000
    mt5 = FakeMT5(
        responses=[[tick(base + 100, bid="NaN")]],
        latest=[tick(base + 100), tick(base + 100)],
    )
    with pytest.raises(RuntimeError, match="invalid bid/ask"):
        run_collection_diagnostic(mt5, samples=2)
    assert mt5.calls[-1] == ("shutdown",)


def test_collection_diagnostic_rejects_full_batch_safety_ceiling():
    base = 1796904000000
    rows = [tick(base + 100)]
    mt5 = FakeMT5(
        responses=[rows * 100_000],
        latest=[tick(base + 100), tick(base + 100)],
    )
    with pytest.raises(RuntimeError, match="safety ceiling"):
        run_collection_diagnostic(mt5, samples=2)
    assert mt5.calls[-1] == ("shutdown",)



class EmptyArrayLike:
    """Minimal NumPy-like empty result whose truth value is ambiguous."""

    def __len__(self):
        return 0

    def __bool__(self):
        raise ValueError("the truth value of an empty array is ambiguous")

    def __iter__(self):
        return iter(())


def test_collection_diagnostic_accepts_empty_array_like_history_result():
    base = 1796904000000
    mt5 = FakeMT5(
        responses=[EmptyArrayLike(), EmptyArrayLike()],
        latest=[tick(base + 100), tick(base + 100), tick(base + 100)],
    )
    result = run_collection_diagnostic(
        mt5, samples=2, interval_ms=100, overlap_seconds=5,
        monotonic_ns=iter([0, 1_000_000, 2_000_000, 3_000_000]).__next__,
        sleep=lambda _: None,
    )
    assert result["summary"]["fetched_rows"] == 0
    assert result["summary"]["empty_polls"] == 2
    assert mt5.calls[-1] == ("shutdown",)


def test_collection_diagnostic_exports_broker_contract_specification():
    base = 1796904000000
    mt5 = FakeMT5(
        responses=[[tick(base + 100)], [tick(base + 100)]],
        latest=[tick(base + 100), tick(base + 100), tick(base + 100)],
    )
    result = run_collection_diagnostic(
        mt5, samples=2, interval_ms=100,
        monotonic_ns=iter([0, 1, 2, 3]).__next__, sleep=lambda _: None,
    )
    spec = result["contract_specification"]
    assert spec["complete"] is True
    assert spec["fields"]["trade_contract_size"] == 100.0
    assert spec["fields"]["volume_min"] == 0.01
    assert spec["fields"]["currency_profit"] == "USD"
    assert spec["missing_fields"] == []


def test_contract_specification_reports_missing_metadata_without_inventing_values():
    from app.data.exness_collection_diagnostic import _contract_specification

    spec = _contract_specification(SimpleNamespace(name="XAUUSDm", digits=2))
    assert spec["fields"] == {"digits": 2}
    assert spec["complete"] is False
    assert "trade_contract_size" in spec["missing_fields"]
