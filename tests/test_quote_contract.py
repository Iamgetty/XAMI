from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.data.quote_contract import NormalizedQuote

UTC = timezone.utc


def quote(**overrides):
    values = {
        "provider": "provider-a",
        "feed_id": "account-feed-1",
        "instrument": "XAUUSD",
        "source_timestamp": datetime(2026, 1, 1, tzinfo=UTC),
        "bid": "2000.10",
        "ask": "2000.20",
    }
    values.update(overrides)
    return NormalizedQuote(**values)


def test_quote_preserves_decimal_prices_and_provider_identity():
    item = quote()
    assert item.bid == Decimal("2000.10")
    assert item.ask == Decimal("2000.20")
    assert item.source_id == "provider-a:account-feed-1"
    assert item.spread == Decimal("0.10")
    assert item.midpoint == Decimal("2000.15")


def test_source_and_receive_timestamps_normalize_to_utc():
    offset = timezone(timedelta(hours=2))
    item = quote(
        source_timestamp=datetime(2026, 1, 1, 2, tzinfo=offset),
        received_at=datetime(2026, 1, 1, 2, 0, 0, 500000, tzinfo=offset),
    )
    assert item.source_timestamp == datetime(2026, 1, 1, tzinfo=UTC)
    assert item.received_at == datetime(2026, 1, 1, 0, 0, 0, 500000, tzinfo=UTC)


@pytest.mark.parametrize("instrument", ["GC", "XAUUSD-FUT", "GOLD", "XAUUSD_CFD"])
def test_other_instrument_definitions_are_not_coerced(instrument):
    with pytest.raises(ValueError, match="exactly XAUUSD"):
        quote(instrument=instrument)


def test_naive_timestamps_are_rejected():
    with pytest.raises(ValueError, match="timezone-aware"):
        quote(source_timestamp=datetime(2026, 1, 1))


@pytest.mark.parametrize(
    ("bid", "ask"),
    [("0", "1"), ("NaN", "2"), ("Infinity", "3"), ("2001", "2000")],
)
def test_invalid_or_crossed_prices_are_rejected(bid, ask):
    with pytest.raises(ValueError):
        quote(bid=bid, ask=ask)


def test_size_fields_require_explicit_semantics():
    with pytest.raises(ValueError, match="size_semantics"):
        quote(bid_size="12.5")
    item = quote(bid_size="12.5", ask_size="9", size_semantics="provider quote size")
    assert item.bid_size == Decimal("12.5")
    assert item.size_semantics == "provider quote size"


def test_negative_or_non_finite_sizes_are_rejected():
    with pytest.raises(ValueError, match="non-negative"):
        quote(bid_size="-1", size_semantics="unknown")
    with pytest.raises(ValueError, match="non-negative"):
        quote(ask_size="NaN", size_semantics="unknown")


def test_conversion_to_existing_tick_keeps_provider_feed_separate():
    item = quote()
    tick = item.to_tick()
    assert tick.symbol == "XAUUSD"
    assert tick.source == "provider-a:account-feed-1"
    assert tick.timestamp == item.source_timestamp
    assert tick.bid == 2000.10
