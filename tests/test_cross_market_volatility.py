from datetime import datetime, timedelta, timezone

import pytest

from app.intelligence.cross_market import GoldMarketObservation
from app.intelligence.cross_market_volatility import CrossMarketVolatilityAnalyzer

UTC = timezone.utc
T0 = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)


def observation(second, price, *, instrument="XAUUSD", contract_month=None):
    return GoldMarketObservation(
        provider="provider-a", feed_id="feed-a", instrument=instrument,
        market_type="gold_future" if contract_month else "broker_cfd",
        source_timestamp=T0 + timedelta(seconds=second),
        received_at=T0 + timedelta(seconds=second, milliseconds=100),
        bid=price, ask=str(float(price) + 0.2), currency="USD",
        quote_unit="USD/oz", rights_status="research_approved",
        rights_evidence_ref="test-rights", contract_month=contract_month,
    )


def test_realized_volatility_is_calculated_within_exact_stream_identity():
    rows = [
        observation(0, "2000"),
        observation(1, "2002"),
        observation(2, "2001"),
        observation(3, "2004"),
    ]
    result = CrossMarketVolatilityAnalyzer().analyze(
        rows, event_time=T0 + timedelta(seconds=3),
        availability_time=T0 + timedelta(seconds=3, milliseconds=200),
    )
    feature = result.streams[0]
    assert result.diagnostic_only is True
    assert feature.status == "READY"
    assert feature.observation_count == 4
    assert feature.return_count == 3
    assert feature.realized_volatility_bps > 0
    assert feature.mean_absolute_return_bps > 0
    assert feature.max_absolute_return_bps >= feature.mean_absolute_return_bps
    assert feature.coverage == timedelta(seconds=3)
    assert feature.median_interval == timedelta(seconds=1)


def test_future_or_late_observations_fail_closed_at_analyzer_boundary():
    with pytest.raises(ValueError, match="beyond causal cutoffs"):
        CrossMarketVolatilityAnalyzer().analyze(
            [observation(1, "2000")],
            event_time=T0, availability_time=T0,
        )


def test_large_sampling_gap_can_be_excluded_without_forward_filling():
    rows = [observation(0, "2000"), observation(1, "2001"),
            observation(20, "2002"), observation(21, "2003")]
    result = CrossMarketVolatilityAnalyzer().analyze(
        rows, event_time=T0 + timedelta(seconds=21),
        availability_time=T0 + timedelta(seconds=22),
        max_interval_gap=timedelta(seconds=2),
    )
    feature = result.streams[0]
    assert feature.observation_count == 4
    assert feature.return_count == 2
    assert feature.status == "READY"
    assert feature.coverage == timedelta(seconds=21)


def test_distinct_futures_contracts_are_never_combined():
    rows = [
        observation(0, "2000", instrument="GC", contract_month="2027-02"),
        observation(1, "2001", instrument="GC", contract_month="2027-02"),
        observation(2, "2002", instrument="GC", contract_month="2027-02"),
        observation(0, "2100", instrument="GC", contract_month="2027-04"),
        observation(1, "2101", instrument="GC", contract_month="2027-04"),
        observation(2, "2102", instrument="GC", contract_month="2027-04"),
    ]
    result = CrossMarketVolatilityAnalyzer().analyze(
        rows, event_time=T0 + timedelta(seconds=2),
        availability_time=T0 + timedelta(seconds=3),
    )
    assert len(result.streams) == 2
    assert {item.contract_month for item in result.streams} == {"2027-02", "2027-04"}


def test_capacity_and_minimum_return_validation():
    analyzer = CrossMarketVolatilityAnalyzer(max_streams=1)
    rows = [observation(0, "2000"), observation(1, "2001"), observation(2, "2002")]
    with pytest.raises(ValueError, match="min_returns"):
        analyzer.analyze(
            rows, event_time=T0 + timedelta(seconds=2),
            availability_time=T0 + timedelta(seconds=3), min_returns=1,
        )
    second_stream = GoldMarketObservation(
        provider="provider-b", feed_id="feed-b", instrument="XAUUSD",
        market_type="spot_otc", source_timestamp=T0,
        received_at=T0 + timedelta(milliseconds=100),
        bid="2000", ask="2000.2", currency="USD", quote_unit="USD/oz",
        rights_status="research_approved", rights_evidence_ref="test-rights",
    )
    with pytest.raises(ValueError, match="stream count exceeds"):
        analyzer.analyze(
            rows + [second_stream],
            event_time=T0 + timedelta(seconds=2),
            availability_time=T0 + timedelta(seconds=3),
        )
