from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.data.mt5_readonly import MT5InstrumentSpecification, MT5ReadOnlyQuoteSource

UTC = timezone.utc
START = datetime(2026, 12, 10, 12, 0, 0, tzinfo=UTC)
END = datetime(2026, 12, 10, 12, 1, 0, tzinfo=UTC)


def specification(**overrides):
    values = dict(
        trade_contract_size=100, digits=2, point=0.01,
        trade_tick_size=0.01, trade_tick_value=1.0,
        volume_min=0.01, volume_max=200.0, volume_step=0.01,
        currency_base="XAU", currency_profit="USD", currency_margin="USD",
        trade_calc_mode=0, trade_mode=4,
    )
    values.update(overrides)
    return MT5InstrumentSpecification(**values)


class FakeMT5:
    COPY_TICKS_ALL = 0

    def __init__(self, *, symbol="XAUUSD", tick="default", selected=True, history=None, info_overrides=None):
        values = dict(name=symbol, **{
            "trade_contract_size": 100, "digits": 2, "point": 0.01,
            "trade_tick_size": 0.01, "trade_tick_value": 1.0,
            "volume_min": 0.01, "volume_max": 200.0, "volume_step": 0.01,
            "currency_base": "XAU", "currency_profit": "USD", "currency_margin": "USD",
            "trade_calc_mode": 0, "trade_mode": 4,
        })
        values.update(info_overrides or {})
        self.info = SimpleNamespace(**values)
        self.tick = SimpleNamespace(time_msc=1796904000123, bid=4200.10, ask=4200.20) if tick == "default" else tick
        self.selected = selected
        self.history = history if history is not None else []
        self.calls = []

    def symbol_info(self, symbol):
        self.calls.append(("symbol_info", symbol))
        return self.info

    def symbol_select(self, symbol, enable):
        self.calls.append(("symbol_select", symbol, enable))
        return self.selected

    def symbol_info_tick(self, symbol):
        self.calls.append(("symbol_info_tick", symbol))
        return self.tick

    def copy_ticks_range(self, symbol, start, end, flags):
        self.calls.append(("copy_ticks_range", symbol, start, end, flags))
        return self.history

    def last_error(self):
        return (1, "fake error")


def tick(ms, bid=4200.10, ask=4200.20):
    return SimpleNamespace(time_msc=ms, bid=bid, ask=ask)


def test_reads_xauusd_bid_ask_and_millisecond_timestamp():
    mt5 = FakeMT5()
    received = datetime(2026, 12, 10, 12, 0, 1, tzinfo=UTC)
    quote = MT5ReadOnlyQuoteSource(mt5, clock=lambda: received).read_latest()
    assert quote.instrument == "XAUUSD"
    assert quote.provider == "Exness-MT5"
    assert quote.source_timestamp == datetime(2026, 12, 10, 12, 0, 0, 123000, tzinfo=UTC)
    assert quote.received_at == received
    assert str(quote.bid) == "4200.1"
    assert str(quote.ask) == "4200.2"
    assert quote.raw_payload["broker_symbol"] == "XAUUSD"
    assert [call[0] for call in mt5.calls] == ["symbol_info", "symbol_select", "symbol_info_tick"]


def test_rejects_suffixed_symbol_without_verified_contract_mapping():
    with pytest.raises(ValueError, match="verified instrument specification"):
        MT5ReadOnlyQuoteSource(FakeMT5(), symbol="XAUUSDm")


def test_accepts_xauusdm_only_with_matching_verified_contract_specification():
    mt5 = FakeMT5(symbol="XAUUSDm")
    source = MT5ReadOnlyQuoteSource(
        mt5, symbol="XAUUSDm", verified_specification=specification()
    )
    quote = source.read_latest()
    assert quote.instrument == "XAUUSD"
    assert quote.raw_payload["broker_symbol"] == "XAUUSDm"
    assert quote.raw_payload["verified_instrument_specification"]["trade_contract_size"] == "100"


def test_rejects_xauusdm_if_any_contract_field_differs():
    mt5 = FakeMT5(symbol="XAUUSDm", info_overrides={"trade_contract_size": 10})
    source = MT5ReadOnlyQuoteSource(
        mt5, symbol="XAUUSDm", verified_specification=specification()
    )
    with pytest.raises(RuntimeError, match="differs from the verified mapping"):
        source.read_latest()


def test_rejects_missing_required_contract_metadata():
    mt5 = FakeMT5(symbol="XAUUSDm", info_overrides={"trade_tick_size": None})
    source = MT5ReadOnlyQuoteSource(
        mt5, symbol="XAUUSDm", verified_specification=specification()
    )
    with pytest.raises(RuntimeError, match="missing required field trade_tick_size"):
        source.read_latest()


def test_rejects_terminal_symbol_identity_mismatch():
    source = MT5ReadOnlyQuoteSource(FakeMT5(symbol="XAUUSDm"))
    with pytest.raises(RuntimeError, match="identity mismatch"):
        source.read_latest()


def test_rejects_missing_millisecond_timestamp():
    source = MT5ReadOnlyQuoteSource(FakeMT5(tick=SimpleNamespace(time_msc=0, bid=4200, ask=4200.1)))
    with pytest.raises(RuntimeError, match="millisecond source timestamp"):
        source.read_latest()


def test_rejects_missing_tick():
    source = MT5ReadOnlyQuoteSource(FakeMT5(tick=None))
    with pytest.raises(RuntimeError, match="no latest tick"):
        source.read_latest()


def test_reads_historical_ticks_in_order_and_retains_equal_timestamps():
    mt5 = FakeMT5(history=[tick(1796904000123), tick(1796904000123, 4200.11, 4200.21), tick(1796904000456)])
    received = datetime(2026, 12, 10, 12, 2, tzinfo=UTC)
    quotes = MT5ReadOnlyQuoteSource(mt5, clock=lambda: received).read_history(START, END)
    assert len(quotes) == 3
    assert quotes[0].source_timestamp == quotes[1].source_timestamp
    assert quotes[2].source_timestamp > quotes[1].source_timestamp
    assert all(quote.received_at == received for quote in quotes)
    assert mt5.calls[-1] == ("copy_ticks_range", "XAUUSD", START, END, mt5.COPY_TICKS_ALL)


def test_xauusdm_historical_reads_keep_broker_symbol_and_verified_mapping():
    mt5 = FakeMT5(symbol="XAUUSDm", history=[tick(1796904000123)])
    source = MT5ReadOnlyQuoteSource(
        mt5, symbol="XAUUSDm", verified_specification=specification()
    )
    quote = source.read_history(START, END)[0]
    assert quote.instrument == "XAUUSD"
    assert quote.raw_payload["broker_symbol"] == "XAUUSDm"


def test_historical_query_rejects_naive_or_reversed_interval():
    source = MT5ReadOnlyQuoteSource(FakeMT5())
    with pytest.raises(ValueError, match="start must be timezone-aware"):
        source.read_history(datetime(2026, 12, 10), END)
    with pytest.raises(ValueError, match="end must be later"):
        source.read_history(END, START)


def test_historical_query_rejects_invalid_limit():
    source = MT5ReadOnlyQuoteSource(FakeMT5())
    with pytest.raises(ValueError, match="max_ticks"):
        source.read_history(START, END, max_ticks=0)


def test_historical_query_enforces_maximum_row_count():
    source = MT5ReadOnlyQuoteSource(FakeMT5(history=[tick(1796904000000), tick(1796904000100)]))
    with pytest.raises(RuntimeError, match="exceeding max_ticks"):
        source.read_history(START, END, max_ticks=1)


def test_historical_query_rejects_out_of_order_rows_instead_of_sorting():
    source = MT5ReadOnlyQuoteSource(FakeMT5(history=[tick(1796904000200), tick(1796904000100)]))
    with pytest.raises(RuntimeError, match="not in chronological order"):
        source.read_history(START, END)


def test_historical_query_filters_second_precision_boundary_spill():
    # Requested boundaries are millisecond-specific while the MT5 bridge may
    # return other rows from the same boundary seconds.
    start = datetime(2026, 12, 10, 12, 0, 0, 123000, tzinfo=UTC)
    end = datetime(2026, 12, 10, 12, 0, 0, 456000, tzinfo=UTC)
    source = FakeMT5(history=[
        tick(1796904000100),  # before exact start
        tick(1796904000123),  # inclusive start
        tick(1796904000456),  # inclusive end
        tick(1796904000500),  # after exact end
    ])
    quotes = MT5ReadOnlyQuoteSource(source).read_history(start, end)
    assert [q.source_timestamp.microsecond for q in quotes] == [123000, 456000]


def test_historical_query_returns_empty_tuple_for_no_data():
    source = FakeMT5(history=[])
    assert MT5ReadOnlyQuoteSource(source).read_history(START, END) == ()


def test_historical_query_reports_terminal_errors():
    class BrokenMT5(FakeMT5):
        def copy_ticks_range(self, symbol, start, end, flags):
            return None

    with pytest.raises(RuntimeError, match="fake error"):
        MT5ReadOnlyQuoteSource(BrokenMT5()).read_history(START, END)


def test_never_calls_trade_methods():
    mt5 = FakeMT5(history=[tick(1796904000123)])
    MT5ReadOnlyQuoteSource(mt5).read_latest()
    MT5ReadOnlyQuoteSource(mt5).read_history(START, END)
    allowed = {"symbol_info", "symbol_select", "symbol_info_tick", "copy_ticks_range"}
    assert all(call[0] in allowed for call in mt5.calls)


def test_preserves_mql5_terminal_tick_metadata_without_claiming_wire_payload():
    record = SimpleNamespace(
        time_msc=1796904000123, bid=4200.10, ask=4200.20,
        flags=6, last=4200.15, volume=12, volume_real=12.5,
    )
    quote = MT5ReadOnlyQuoteSource(FakeMT5(tick=record)).read_latest()
    assert quote.raw_payload == {
        "broker_symbol": "XAUUSD",
        "time_msc": 1796904000123,
        "flags": 6,
        "last": 4200.15,
        "volume": 12,
        "volume_real": 12.5,
    }
