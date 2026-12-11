from datetime import datetime, timedelta, timezone

import pytest

from app.intelligence.cross_market import CrossMarketGoldContext, GoldMarketObservation


UTC = timezone.utc
T0 = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


def obs(i, *, provider="vendor-a", feed="gold-cfd", instrument="XAUUSD",
        market_type="broker_cfd", contract_month=None, price=2000,
        rights_status="research_approved"):
    at = T0 + timedelta(seconds=i)
    return GoldMarketObservation(
        provider=provider,
        feed_id=feed,
        instrument=instrument,
        market_type=market_type,
        contract_month=contract_month,
        source_timestamp=at,
        received_at=at + timedelta(milliseconds=50),
        bid=price,
        ask=price + 0.1,
        currency="USD",
        quote_unit="USD/oz",
        rights_status=rights_status,
        rights_evidence_ref="approved-test-rights",
    )


def test_keeps_provider_feeds_and_market_types_as_separate_streams():
    context = CrossMarketGoldContext()
    context.ingest(obs(0))
    context.ingest(obs(0, provider="vendor-b", feed="spot", market_type="spot_otc", price=2010))
    context.ingest(obs(0, provider="exchange", feed="comex", instrument="GCZ26",
                       market_type="gold_future", contract_month="2026-12", price=2025))
    states = context.snapshot(as_of=T0 + timedelta(seconds=1))
    assert len(states) == 3
    assert {state.market_type for state in states} == {"broker_cfd", "spot_otc", "gold_future"}
    assert {state.provider for state in states} == {"vendor-a", "vendor-b", "exchange"}


def test_calculates_return_only_within_same_instrument_stream():
    context = CrossMarketGoldContext()
    context.ingest(obs(0, price=2000))
    context.ingest(obs(1, price=2002))
    state, = context.snapshot(as_of=T0 + timedelta(seconds=2))
    assert state.status == "READY"
    assert state.change_bps == pytest.approx(10.0, abs=0.01)


def test_never_compares_absolute_prices_between_different_instruments():
    context = CrossMarketGoldContext()
    context.ingest(obs(0, instrument="GLD", market_type="gold_etf", price=200))
    context.ingest(obs(1, instrument="GLD", market_type="gold_etf", price=201))
    context.ingest(obs(0, instrument="XAUUSD", market_type="spot_otc", provider="spot", price=2000))
    context.ingest(obs(1, instrument="XAUUSD", market_type="spot_otc", provider="spot", price=2020))
    states = context.snapshot(as_of=T0 + timedelta(seconds=2))
    assert len(states) == 2
    assert all(state.change_bps is not None for state in states)
    assert {state.instrument for state in states} == {"GLD", "XAUUSD"}


def test_stale_source_does_not_publish_a_current_change():
    context = CrossMarketGoldContext()
    context.ingest(obs(0, price=2000))
    context.ingest(obs(1, price=2001))
    state, = context.snapshot(
        as_of=T0 + timedelta(seconds=10),
        max_source_age=timedelta(seconds=2),
        max_receive_age=timedelta(seconds=2),
    )
    assert state.status == "STALE"
    assert state.change_bps is None


def test_future_source_or_receive_timestamp_is_not_used():
    context = CrossMarketGoldContext()
    context.ingest(obs(2, price=2000))
    state, = context.snapshot(as_of=T0 + timedelta(seconds=1))
    assert state.status == "NO_DATA"
    assert state.change_bps is None


def test_requires_approved_rights_before_ingestion():
    with pytest.raises(PermissionError, match="approved data rights"):
        obs(0, rights_status="pending")


def test_future_contract_month_is_mandatory_and_not_allowed_for_other_types():
    with pytest.raises(ValueError, match="contract_month"):
        obs(0, market_type="gold_future")
    with pytest.raises(ValueError, match="only valid"):
        obs(0, contract_month="2026-12")


def test_stream_rejects_out_of_order_and_duplicate_source_timestamps():
    context = CrossMarketGoldContext()
    context.ingest(obs(2))
    with pytest.raises(ValueError, match="strictly chronological"):
        context.ingest(obs(1))
    with pytest.raises(ValueError, match="strictly chronological"):
        context.ingest(obs(2))


def test_stream_capacity_fails_closed_without_evicting_existing_stream():
    context = CrossMarketGoldContext(max_streams=1)
    context.ingest(obs(0))
    with pytest.raises(RuntimeError, match="no stream was evicted"):
        context.ingest(obs(0, provider="vendor-b"))
    assert context.stream_count == 1


def test_observation_rejects_crossed_quotes_and_naive_timestamps():
    with pytest.raises(ValueError, match="ask must be greater"):
        GoldMarketObservation(
            provider="p", feed_id="f", instrument="XAUUSD", market_type="spot_otc",
            source_timestamp=T0, received_at=T0, bid=2001, ask=2000,
            currency="USD", quote_unit="USD/oz", rights_status="research_approved",
            rights_evidence_ref="rights",
        )
    with pytest.raises(ValueError, match="timezone-aware"):
        GoldMarketObservation(
            provider="p", feed_id="f", instrument="XAUUSD", market_type="spot_otc",
            source_timestamp=datetime(2026, 12, 11), received_at=T0, bid=2000, ask=2001,
            currency="USD", quote_unit="USD/oz", rights_status="research_approved",
            rights_evidence_ref="rights",
        )


def test_bounded_history_keeps_recent_observations_only():
    context = CrossMarketGoldContext(max_observations_per_stream=3)
    for i in range(5):
        context.ingest(obs(i, price=2000 + i))
    state, = context.snapshot(as_of=T0 + timedelta(seconds=5), lookback=timedelta(seconds=10))
    assert state.observation_count == 3
    assert state.change_bps == pytest.approx((2004.05 / 2002.05 - 1) * 10000, rel=1e-6)


def test_futures_contracts_are_never_merged_across_roll_months():
    context = CrossMarketGoldContext()
    context.ingest(obs(0, instrument="GCZ26", market_type="gold_future", contract_month="2026-12"))
    context.ingest(obs(1, instrument="GCG27", market_type="gold_future", contract_month="2027-02"))
    assert context.stream_count == 2
    states = context.snapshot(as_of=T0 + timedelta(seconds=2))
    assert {state.contract_month for state in states} == {"2026-12", "2027-02"}



def test_snapshot_separates_market_event_time_from_decision_availability_time():
    context = CrossMarketGoldContext()
    context.ingest(obs(0, price=2000))
    context.ingest(obs(1, price=2002))
    # This observation is available by wall-clock time but its market event is
    # later than the XAUUSD decision's event-time cutoff.
    future_market_event = GoldMarketObservation(
        provider="vendor-a", feed_id="gold-cfd", instrument="XAUUSD",
        market_type="broker_cfd", source_timestamp=T0 + timedelta(seconds=2),
        received_at=T0 + timedelta(seconds=1, milliseconds=500),
        bid=2005, ask=2005.1, currency="USD", quote_unit="USD/oz",
        rights_status="research_approved", rights_evidence_ref="approved-test-rights",
    )
    # This event occurred before the decision but arrived after it; it must not
    # be used by the historical decision replay.
    late_arrival = GoldMarketObservation(
        provider="vendor-a", feed_id="gold-cfd", instrument="XAUUSD",
        market_type="broker_cfd", source_timestamp=T0 + timedelta(milliseconds=1400),
        received_at=T0 + timedelta(seconds=2, milliseconds=100),
        bid=2006, ask=2006.1, currency="USD", quote_unit="USD/oz",
        rights_status="research_approved", rights_evidence_ref="approved-test-rights",
    )
    context.ingest(future_market_event)
    context.ingest(late_arrival)
    state, = context.snapshot(
        as_of=T0 + timedelta(seconds=1, milliseconds=500),
        received_as_of=T0 + timedelta(seconds=2),
        max_source_age=timedelta(seconds=5),
        max_receive_age=timedelta(seconds=5),
    )
    assert state.status == "READY"
    assert state.observed_at == T0 + timedelta(seconds=1)
    assert state.change_bps == pytest.approx(10.0, abs=0.01)
    assert state.source_age == timedelta(milliseconds=500)
    assert state.receive_age == timedelta(milliseconds=950)


def test_snapshot_defaults_receive_cutoff_to_as_of_for_backward_compatibility():
    context = CrossMarketGoldContext()
    context.ingest(obs(0))
    state, = context.snapshot(as_of=T0 + timedelta(seconds=1))
    assert state.observed_at == T0
