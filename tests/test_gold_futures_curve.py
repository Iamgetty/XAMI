from datetime import datetime, timedelta, timezone

import pytest

from app.intelligence.gold_futures_curve import (
    GoldFutureContract, GoldFutureQuote, GoldFuturesCurve,
)

UTC = timezone.utc
T0 = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)


def contract(month, expiry_day, notice_day, *, provider="feed-a", unit="USD/oz", tick="0.1"):
    return GoldFutureContract(
        instrument="GC", contract_month=month,
        last_trade_at=T0 + timedelta(days=expiry_day),
        first_notice_at=T0 + timedelta(days=notice_day) if notice_day is not None else None,
        currency="USD", quote_unit=unit, tick_size=tick,
        provider=provider, metadata_evidence_ref="synthetic-contract-calendar",
    )


def quote(month, price, second=0, *, days=0, provider="feed-a", unit="USD/oz", received_second=None):
    return GoldFutureQuote(
        provider=provider, instrument="GC", contract_month=month,
        source_timestamp=T0 + timedelta(days=days, seconds=second),
        received_at=T0 + timedelta(days=days, seconds=second if received_second is None else received_second),
        bid=str(price), ask=str(Decimal(price) + Decimal("0.2")),
        currency="USD", quote_unit=unit, rights_status="research_approved",
        rights_evidence_ref="synthetic-test-rights",
    )


from decimal import Decimal


def make_curve():
    return GoldFuturesCurve(
        [contract("2027-02", 30, 28), contract("2027-04", 90, 80)],
        roll_window=timedelta(days=10), max_quote_age=timedelta(seconds=5),
        max_pair_skew=timedelta(seconds=2),
    )


def test_calendar_spread_and_carry_are_computed_only_for_matching_contract_quotes():
    curve = make_curve()
    result = curve.snapshot(
        [quote("2027-02", "2000"), quote("2027-04", "2010")],
        event_time=T0, availability_time=T0 + timedelta(seconds=1),
    )
    spread = result.calendar_spreads[0]
    assert spread.status == "READY"
    assert spread.spread == pytest.approx(10.0)
    assert spread.spread_ticks == pytest.approx(100.0)
    assert spread.annualized_carry_percent == pytest.approx(3.0415146, rel=1e-5)
    assert result.suggested_roll_pair is None


def test_roll_window_identifies_expiring_contract_and_next_month_without_blending():
    curve = make_curve()
    event = T0 + timedelta(days=25)
    result = curve.snapshot(
        [quote("2027-02", "2000", days=25), quote("2027-04", "2010", days=25)],
        event_time=event, availability_time=event + timedelta(seconds=1),
    )
    assert result.contracts[0].roll_window_active is True
    assert result.suggested_roll_pair == ("2027-02", "2027-04")
    assert result.contracts[0].contract_month == "2027-02"
    assert result.contracts[1].contract_month == "2027-04"


def test_first_notice_passed_contract_is_not_used_for_curve():
    curve = make_curve()
    event = T0 + timedelta(days=29)
    result = curve.snapshot(
        [quote("2027-02", "2000", days=29), quote("2027-04", "2010", days=29)],
        event_time=event, availability_time=event + timedelta(seconds=1),
    )
    assert result.contracts[0].status == "FIRST_NOTICE_PASSED"
    assert result.calendar_spreads == ()


def test_late_and_future_quotes_are_excluded_by_both_clocks():
    curve = make_curve()
    future = quote("2027-02", "2000", second=10)
    late = quote("2027-04", "2010", second=0, received_second=20)
    result = curve.snapshot(
        [future, late], event_time=T0 + timedelta(seconds=5),
        availability_time=T0 + timedelta(seconds=5),
    )
    assert [state.status for state in result.contracts] == ["NO_DATA", "NO_DATA"]


def test_contract_quotes_with_different_source_times_are_not_compared_when_skewed():
    curve = make_curve()
    result = curve.snapshot(
        [quote("2027-02", "2000", second=0), quote("2027-04", "2010", second=5)],
        event_time=T0 + timedelta(seconds=5), availability_time=T0 + timedelta(seconds=5),
    )
    assert result.calendar_spreads[0].status == "STALE"


def test_wrong_metadata_and_unapproved_rights_fail_closed():
    curve = make_curve()
    with pytest.raises(ValueError, match="no matching registered"):
        curve.snapshot(
            [quote("2027-06", "2020")], event_time=T0, availability_time=T0,
        )
    with pytest.raises(PermissionError):
        GoldFutureQuote(
            provider="feed-a", instrument="GC", contract_month="2027-02",
            source_timestamp=T0, received_at=T0, bid="2000", ask="2000.2",
            currency="USD", quote_unit="USD/oz", rights_status="pending",
            rights_evidence_ref="evidence",
        )


def test_expired_contract_is_marked_and_never_rolled_forward():
    curve = make_curve()
    event = T0 + timedelta(days=31)
    result = curve.snapshot(
        [quote("2027-02", "2000", days=31), quote("2027-04", "2010", days=31)],
        event_time=event, availability_time=event + timedelta(seconds=1),
    )
    assert result.contracts[0].status == "EXPIRED"
    assert result.contracts[1].status == "READY"


def test_duplicate_contract_metadata_is_rejected_and_input_order_is_normalized():
    with pytest.raises(ValueError, match="duplicate"):
        GoldFuturesCurve([contract("2027-02", 30, 20), contract("2027-02", 40, 30)])
    normalized = GoldFuturesCurve([contract("2027-02", 90, 80), contract("2027-04", 30, 20)])
    assert [item.contract_month for item in normalized.contracts] == ["2027-04", "2027-02"]



def test_roll_window_uses_first_notice_and_never_pairs_across_providers():
    contracts = [
        contract("2027-02", 30, 28, provider="feed-a"),
        contract("2027-04", 90, 80, provider="feed-b"),
    ]
    curve = GoldFuturesCurve(contracts, roll_window=timedelta(days=5))
    event = T0 + timedelta(days=25)
    result = curve.snapshot(
        [quote("2027-02", "2000", days=25, provider="feed-a"),
         quote("2027-04", "2010", days=25, provider="feed-b")],
        event_time=event, availability_time=event + timedelta(seconds=1),
    )
    assert result.contracts[0].roll_window_active is True
    assert result.suggested_roll_pair is None



def test_same_contract_expiries_are_allowed_across_independent_providers():
    contracts = [
        contract("2027-02", 30, 28, provider="feed-a"),
        contract("2027-04", 90, 80, provider="feed-a"),
        contract("2027-02", 30, 28, provider="feed-b"),
        contract("2027-04", 90, 80, provider="feed-b"),
    ]
    curve = GoldFuturesCurve(contracts)
    assert len(curve.contracts) == 4
    result = curve.snapshot(
        [quote("2027-02", "2000", provider="feed-a"),
         quote("2027-04", "2010", provider="feed-a"),
         quote("2027-02", "2001", provider="feed-b"),
         quote("2027-04", "2011", provider="feed-b")],
        event_time=T0, availability_time=T0 + timedelta(seconds=1),
    )
    ready = [spread for spread in result.calendar_spreads if spread.status == "READY"]
    incomparable = [spread for spread in result.calendar_spreads if spread.status == "NOT_COMPARABLE"]
    assert len(ready) == 2
    assert len(incomparable) == 4
