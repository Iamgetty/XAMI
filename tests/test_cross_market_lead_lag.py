from datetime import datetime, timedelta, timezone

import pytest

from app.intelligence.cross_market import GoldMarketObservation
from app.intelligence.cross_market_lead_lag import CrossMarketLeadLagAnalyzer

UTC = timezone.utc
T0 = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)


def row(provider, second, price, *, instrument="XAUUSD", unit="USD/oz", contract=None):
    return GoldMarketObservation(
        provider=provider, feed_id="feed", instrument=instrument,
        market_type="gold_future" if contract else ("broker_cfd" if provider == "a" else "spot_otc"),
        source_timestamp=T0 + timedelta(seconds=second),
        received_at=T0 + timedelta(seconds=second, milliseconds=50),
        bid=price, ask=str(float(price) + 0.2), currency="USD", quote_unit=unit,
        rights_status="research_approved", rights_evidence_ref="test",
        contract_month=contract,
    )


def test_lead_lag_matches_returns_at_explicit_lag_and_is_diagnostic_only():
    rows = []
    for i in range(30):
        price = 2000 + i * 0.5 + (i % 3) * 0.1
        rows.extend([row("a", i, price), row("b", i + 1, price * 1.001)])
    result = CrossMarketLeadLagAnalyzer().analyze(
        rows, event_time=T0 + timedelta(seconds=31),
        availability_time=T0 + timedelta(seconds=32),
        lags=(timedelta(seconds=1),), min_samples=20,
        max_timestamp_skew=timedelta(milliseconds=1),
    )
    assert result.diagnostic_only is True
    assert len(result.pairs) == 2
    assert {(pair.leader[0], pair.follower[0]) for pair in result.pairs} == {("a", "b"), ("b", "a")}
    assert all(pair.status == "READY" for pair in result.pairs)
    assert all(pair.sample_count >= 20 for pair in result.pairs)
    assert all(pair.correlation is not None for pair in result.pairs)


def test_future_or_late_rows_fail_closed():
    with pytest.raises(ValueError, match="causal cutoffs"):
        CrossMarketLeadLagAnalyzer().analyze(
            [row("a", 1, 2000)], event_time=T0, availability_time=T0,
        )


def test_unlike_quote_units_are_not_compared():
    rows = []
    for i in range(8):
        rows.extend([row("a", i, 2000 + i), row("b", i, 100 + i, unit="USD/share")])
    result = CrossMarketLeadLagAnalyzer().analyze(
        rows, event_time=T0 + timedelta(seconds=8),
        availability_time=T0 + timedelta(seconds=9),
        lags=(timedelta(0),), min_samples=3,
    )
    assert result.pairs == ()


def test_futures_contracts_remain_distinct_and_duplicate_times_rejected():
    rows = []
    for i in range(8):
        rows.extend([
            row("a", i, 2000 + i, instrument="GC", contract="2027-02"),
            row("a", i, 2100 + i, instrument="GC", contract="2027-04"),
        ])
    result = CrossMarketLeadLagAnalyzer().analyze(
        rows, event_time=T0 + timedelta(seconds=8),
        availability_time=T0 + timedelta(seconds=9),
        lags=(timedelta(0),), min_samples=3,
    )
    assert len(result.pairs) == 1
    assert result.pairs[0].leader[-1] != result.pairs[0].follower[-1]
    with pytest.raises(ValueError, match="duplicate source timestamp"):
        CrossMarketLeadLagAnalyzer().analyze(
            rows + [rows[0]], event_time=T0 + timedelta(seconds=8),
            availability_time=T0 + timedelta(seconds=9),
        )


def test_gap_exclusion_and_capacity_limits():
    rows = [row("a", 0, 2000), row("a", 1, 2001), row("a", 20, 2002), row("a", 21, 2003),
            row("b", 0, 2000), row("b", 1, 2001), row("b", 20, 2002), row("b", 21, 2003)]
    analyzer = CrossMarketLeadLagAnalyzer(max_pairs=1)
    result = analyzer.analyze(
        rows, event_time=T0 + timedelta(seconds=21),
        availability_time=T0 + timedelta(seconds=22),
        lags=(timedelta(0),), max_interval_gap=timedelta(seconds=2), min_samples=3,
    )
    assert result.pairs[0].sample_count == 2
    assert result.pairs[0].status == "INSUFFICIENT_SAMPLES"
    with pytest.raises(ValueError, match="pair count exceeds"):
        analyzer.analyze(
            rows + [row("c", 0, 2000)],
            event_time=T0 + timedelta(seconds=21),
            availability_time=T0 + timedelta(seconds=22),
            lags=(timedelta(0),),
        )


def test_positive_lag_checks_both_possible_leaders():
    rows = []
    for i in range(30):
        movement = 0.4 + (i % 4) * 0.07
        price = 2000 + i * 0.5 + (i % 3) * 0.1
        rows.extend([
            row("a", i, price),
            row("b", i + 1, price * (1 + movement / 10_000)),
        ])
    result = CrossMarketLeadLagAnalyzer().analyze(
        rows, event_time=T0 + timedelta(seconds=31),
        availability_time=T0 + timedelta(seconds=32),
        lags=(timedelta(seconds=1),), min_samples=20,
        max_timestamp_skew=timedelta(milliseconds=1),
    )
    assert len(result.pairs) == 2
    by_direction = {(pair.leader[0], pair.follower[0]): pair for pair in result.pairs}
    assert by_direction[("a", "b")].sample_count >= 20
    assert by_direction[("b", "a")].sample_count >= 20


def test_zero_lag_is_emitted_once_and_directional_capacity_is_enforced():
    rows = []
    for i in range(8):
        rows.extend([row("a", i, 2000 + i), row("b", i, 2001 + i)])
    analyzer = CrossMarketLeadLagAnalyzer(max_pairs=1)
    result = analyzer.analyze(
        rows, event_time=T0 + timedelta(seconds=8),
        availability_time=T0 + timedelta(seconds=9),
        lags=(timedelta(0),), min_samples=3,
    )
    assert len(result.pairs) == 1
    with pytest.raises(ValueError, match="pair count exceeds"):
        analyzer.analyze(
            rows, event_time=T0 + timedelta(seconds=8),
            availability_time=T0 + timedelta(seconds=9),
            lags=(timedelta(seconds=1),), min_samples=3,
        )
