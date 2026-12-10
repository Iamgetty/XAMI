from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.data.mt5_readonly import MT5ReadOnlyQuoteSource

UTC = timezone.utc


class FakeMT5:
    def __init__(self, *, symbol="XAUUSD", tick="default", selected=True):
        self.info = SimpleNamespace(name=symbol)
        self.tick = SimpleNamespace(time_msc=1796904000123, bid=4200.10, ask=4200.20) if tick == "default" else tick
        self.selected = selected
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
    assert [call[0] for call in mt5.calls] == ["symbol_info", "symbol_select", "symbol_info_tick"]


def test_rejects_suffixed_symbol_without_contract_mapping():
    with pytest.raises(ValueError, match="exactly XAUUSD"):
        MT5ReadOnlyQuoteSource(FakeMT5(), symbol="XAUUSDm")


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


def test_never_calls_trade_methods():
    mt5 = FakeMT5()
    MT5ReadOnlyQuoteSource(mt5).read_latest()
    assert all(call[0] in {"symbol_info", "symbol_select", "symbol_info_tick"} for call in mt5.calls)
