from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.data.exness_probe import run_probe

UTC = timezone.utc
NOW = datetime(2026, 12, 11, 9, 0, 0, tzinfo=UTC)


class FakeMT5:
    COPY_TICKS_ALL = 0

    def __init__(self, *, connected=True, symbol="XAUUSDm", tick=None, history=None):
        self.connected = connected
        self.info = SimpleNamespace(
            name=symbol, trade_contract_size=100, digits=2, point=0.01,
            trade_tick_size=0.01, trade_tick_value=1.0, volume_min=0.01,
            volume_max=200.0, volume_step=0.01, currency_base="XAU",
            currency_profit="USD", currency_margin="USD", trade_calc_mode=0,
            trade_mode=4,
        )
        self.tick = tick or SimpleNamespace(
            time_msc=1796979600123, bid=4200.10, ask=4200.20
        )
        self.history = history if history is not None else [
            {"time_msc": 1796979599000}, {"time_msc": 1796979600000}
        ]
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

    def copy_ticks_range(self, symbol, start, end, flags):
        self.calls.append(("copy_ticks_range", symbol, start, end, flags))
        return self.history

    def shutdown(self):
        self.calls.append(("shutdown",))


def test_probe_reports_symbol_spec_and_read_only_quote_without_account_data():
    mt5 = FakeMT5()
    result = run_probe(mt5, now=NOW)
    assert result["broker_symbol"] == "XAUUSDm"
    assert result["canonical_instrument"] == "XAUUSD"
    assert result["contract_specification"]["trade_contract_size"] == "100"
    assert result["latest_quote"]["bid"] == "4200.1"
    assert result["latest_quote"]["ask"] == "4200.2"
    assert result["history_probe"]["returned_tick_count"] == 2
    assert result["persistence"] == "none; output is stdout only"
    assert "account_info" not in {call[0] for call in mt5.calls}
    assert mt5.calls[-1] == ("shutdown",)


def test_history_window_uses_broker_tick_clock_not_local_pc_clock():
    mt5 = FakeMT5()
    local_clock_far_ahead = datetime(2026, 12, 11, 12, 0, 0, tzinfo=UTC)
    result = run_probe(mt5, now=local_clock_far_ahead)
    assert result["history_probe"]["returned_tick_count"] == 2
    assert result["history_probe"]["requested_end_utc"] == (
        "2026-12-11T09:00:00.123000+00:00"
    )


def test_probe_filters_second_precision_boundary_spill_from_exact_window():
    mt5 = FakeMT5(history=[
        {"time_msc": 1796979539000},  # before requested 60-second window
        {"time_msc": 1796979541000},
        {"time_msc": 1796979599000},
        {"time_msc": 1796979600123},
        {"time_msc": 1796979600999},  # after latest-tick millisecond boundary
    ])
    result = run_probe(mt5, now=NOW)
    assert result["history_probe"]["returned_tick_count"] == 3
    assert result["history_probe"]["first_source_timestamp_utc"] == (
        "2026-12-11T08:59:01+00:00"
    )
    assert result["history_probe"]["last_source_timestamp_utc"] == (
        "2026-12-11T09:00:00.123000+00:00"
    )


def test_probe_fails_closed_when_terminal_is_disconnected():
    mt5 = FakeMT5(connected=False)
    with pytest.raises(RuntimeError, match="not connected"):
        run_probe(mt5, now=NOW)
    assert mt5.calls[-1] == ("shutdown",)


def test_probe_rejects_any_symbol_other_than_exact_xauusdm():
    mt5 = FakeMT5()
    with pytest.raises(ValueError, match="restricted to XAUUSDm"):
        run_probe(mt5, symbol="XAUUSD", now=NOW)
    assert mt5.calls == []


def test_probe_rejects_invalid_bid_ask_and_still_shuts_down():
    mt5 = FakeMT5(tick=SimpleNamespace(
        time_msc=1796979600123, bid=4200.20, ask=4200.10
    ))
    with pytest.raises(RuntimeError, match="invalid bid/ask"):
        run_probe(mt5, now=NOW)
    assert mt5.calls[-1] == ("shutdown",)


def test_probe_rejects_invalid_history_window():
    mt5 = FakeMT5()
    with pytest.raises(ValueError, match="history_seconds"):
        run_probe(mt5, history_seconds=301, now=NOW)
    assert mt5.calls == []


def test_probe_filters_history_outside_requested_window():
    mt5 = FakeMT5(history=[{"time_msc": 1796976000000}])
    result = run_probe(mt5, now=NOW)
    assert result["history_probe"]["returned_tick_count"] == 0
    assert result["history_probe"]["first_source_timestamp_utc"] is None
    assert result["history_probe"]["last_source_timestamp_utc"] is None
    assert mt5.calls[-1] == ("shutdown",)


def test_probe_rejects_out_of_order_history():
    mt5 = FakeMT5(history=[
        {"time_msc": 1796979599000}, {"time_msc": 1796979598000}
    ])
    with pytest.raises(RuntimeError, match="not in chronological order"):
        run_probe(mt5, now=NOW)
    assert mt5.calls[-1] == ("shutdown",)
