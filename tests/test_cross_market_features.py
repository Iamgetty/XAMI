from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from app.data.cross_market_event_store import CrossMarketEventStore
from app.intelligence.cross_market import GoldMarketObservation
from app.intelligence.cross_market_features import CrossMarketFeatureBuilder
from app.intelligence.cross_market_replay import CrossMarketArchiveReplayer, ReplayStream

UTC = timezone.utc
T0 = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


def add_series(store, *, provider, feed, instrument="XAUUSD", market_type="broker_cfd",
               contract_month=None, prices=("2000.00", "2002.00"), seconds=(0, 10)):
    ids = []
    for index, (price, second) in enumerate(zip(prices, seconds)):
        at = T0 + timedelta(seconds=second)
        observation = GoldMarketObservation(
            provider=provider, feed_id=feed, instrument=instrument, market_type=market_type,
            contract_month=contract_month, source_timestamp=at,
            received_at=at + timedelta(milliseconds=100),
            bid=price, ask=str(float(price) + 0.1), currency="USD", quote_unit="USD/oz",
            rights_status="research_approved", rights_evidence_ref="synthetic-test-only",
        )
        ids.append(store.append(observation, payload=f"{provider}-{feed}-{index}".encode()))
    return tuple(ids)


def build(store, streams, *, event_second=10, lookback_seconds=10):
    replay = CrossMarketArchiveReplayer(store).replay(
        streams, event_time=T0 + timedelta(seconds=event_second),
        availability_time=T0 + timedelta(seconds=event_second, milliseconds=200),
        lookback=timedelta(seconds=lookback_seconds),
        max_source_age=timedelta(seconds=5), max_receive_age=timedelta(seconds=5),
    )
    return CrossMarketFeatureBuilder().build(replay)


def test_agreement_uses_aligned_independent_xauusd_cfd_and_spot_streams(tmp_path):
    store = CrossMarketEventStore(tmp_path / "features.sqlite")
    a_ids = add_series(store, provider="broker-a", feed="cfd", prices=("2000", "2002"))
    b_ids = add_series(store, provider="spot-b", feed="spot", market_type="spot_otc",
                       prices=("2050", "2052"))
    features = build(store, [ReplayStream("broker-a", "cfd"), ReplayStream("spot-b", "spot")])
    assert features.feature_version == "cross-market-gold-v1"
    assert features.diagnostic_only is True
    assert len(features.source_clock_diagnostics) == 2
    assert all(source.clock_reference_status == "NOT_CALIBRATED" for source in features.sources)
    assert features.excluded_future_event_ids == ()
    assert features.excluded_late_event_ids == ()
    assert len(features.scanned_high_watermarks) == 2
    assert features.xauusd_agreement.status == "READY"
    assert features.xauusd_agreement.direction == "UP"
    assert features.xauusd_agreement.independent_provider_count == 2
    assert {source.provider: source.source_event_ids for source in features.sources} == {
        "broker-a": a_ids, "spot-b": b_ids,
    }
    assert all(source.aligned_change_bps is not None for source in features.sources)


def test_futures_and_etfs_remain_separate_and_do_not_vote_on_xauusd_agreement(tmp_path):
    store = CrossMarketEventStore(tmp_path / "separate-markets.sqlite")
    add_series(store, provider="broker-a", feed="cfd")
    add_series(store, provider="spot-b", feed="spot", market_type="spot_otc",
               prices=("2050", "2052"))
    add_series(store, provider="futures-c", feed="gc", instrument="GCZ26",
               market_type="gold_future", contract_month="2026-12",
               prices=("4200", "4210"))
    add_series(store, provider="etf-d", feed="gld", instrument="GLD", market_type="gold_etf",
               prices=("190", "191"))
    features = build(store, [
        ReplayStream("broker-a", "cfd"), ReplayStream("spot-b", "spot"),
        ReplayStream("futures-c", "gc"), ReplayStream("etf-d", "gld"),
    ])
    assert features.xauusd_agreement.independent_provider_count == 2
    assert {source.instrument for source in features.sources} == {"XAUUSD", "GCZ26", "GLD"}
    assert len(features.sources) == 4


def test_same_provider_multiple_feeds_counts_once_and_conflicting_feeds_are_excluded(tmp_path):
    store = CrossMarketEventStore(tmp_path / "provider-dedupe.sqlite")
    add_series(store, provider="broker-a", feed="cfd-one")
    add_series(store, provider="broker-a", feed="cfd-two", prices=("2010", "2012"))
    add_series(store, provider="spot-b", feed="spot", market_type="spot_otc",
               prices=("2050", "2052"))
    features = build(store, [
        ReplayStream("broker-a", "cfd-one"), ReplayStream("broker-a", "cfd-two"),
        ReplayStream("spot-b", "spot"),
    ])
    assert features.xauusd_agreement.independent_provider_count == 2
    assert features.xauusd_agreement.excluded_provider_count == 0


def test_opposing_provider_returns_produce_down_majority_without_price_comparison(tmp_path):
    store = CrossMarketEventStore(tmp_path / "opposing.sqlite")
    add_series(store, provider="broker-a", feed="cfd", prices=("2000", "1998"))
    add_series(store, provider="spot-b", feed="spot", market_type="spot_otc",
               prices=("2050", "2048"))
    add_series(store, provider="spot-c", feed="spot", market_type="spot_otc",
               prices=("2100", "2102"))
    features = build(store, [
        ReplayStream("broker-a", "cfd"), ReplayStream("spot-b", "spot"),
        ReplayStream("spot-c", "spot"),
    ])
    assert features.xauusd_agreement.direction == "DOWN"
    assert features.xauusd_agreement.negative_provider_count == 2
    assert features.xauusd_agreement.positive_provider_count == 1


def test_end_time_skew_prevents_directional_agreement(tmp_path):
    store = CrossMarketEventStore(tmp_path / "end-skew.sqlite")
    add_series(store, provider="broker-a", feed="cfd", seconds=(0, 10))
    add_series(store, provider="spot-b", feed="spot", market_type="spot_otc",
               prices=("2050", "2052"), seconds=(0, 8))
    features = build(store, [ReplayStream("broker-a", "cfd"), ReplayStream("spot-b", "spot")])
    assert features.xauusd_agreement.status == "WINDOWS_NOT_ALIGNED"
    assert features.xauusd_agreement.direction == "INSUFFICIENT"


def test_inadequate_window_start_coverage_excludes_source_from_agreement(tmp_path):
    store = CrossMarketEventStore(tmp_path / "start-lag.sqlite")
    add_series(store, provider="broker-a", feed="cfd", seconds=(0, 10))
    add_series(store, provider="spot-b", feed="spot", market_type="spot_otc",
               prices=("2050", "2052"), seconds=(3, 10))
    features = build(store, [ReplayStream("broker-a", "cfd"), ReplayStream("spot-b", "spot")])
    assert features.xauusd_agreement.status == "INSUFFICIENT_INDEPENDENT_SOURCES"
    assert features.xauusd_agreement.independent_provider_count == 1


def test_stale_source_does_not_contribute_to_directional_agreement(tmp_path):
    store = CrossMarketEventStore(tmp_path / "stale.sqlite")
    add_series(store, provider="broker-a", feed="cfd", seconds=(0, 10))
    add_series(store, provider="spot-b", feed="spot", market_type="spot_otc",
               prices=("2050", "2052"), seconds=(0, 2))
    replay = CrossMarketArchiveReplayer(store).replay(
        [ReplayStream("broker-a", "cfd"), ReplayStream("spot-b", "spot")],
        event_time=T0 + timedelta(seconds=10), availability_time=T0 + timedelta(seconds=10, milliseconds=200),
        lookback=timedelta(seconds=10), max_source_age=timedelta(seconds=3),
        max_receive_age=timedelta(seconds=3),
    )
    features = CrossMarketFeatureBuilder().build(replay)
    assert features.xauusd_agreement.independent_provider_count == 1
    assert features.xauusd_agreement.status == "INSUFFICIENT_INDEPENDENT_SOURCES"


def test_missing_exact_event_lineage_fails_closed(tmp_path):
    store = CrossMarketEventStore(tmp_path / "lineage.sqlite")
    add_series(store, provider="broker-a", feed="cfd")
    replay = CrossMarketArchiveReplayer(store).replay(
        [ReplayStream("broker-a", "cfd")],
        event_time=T0 + timedelta(seconds=10), availability_time=T0 + timedelta(seconds=10, milliseconds=200),
        lookback=timedelta(seconds=10), max_source_age=timedelta(seconds=5),
        max_receive_age=timedelta(seconds=5),
    )
    with pytest.raises(ValueError, match="missing exact source-event lineage"):
        CrossMarketFeatureBuilder().build(replace(replay, state_lineage=()))

def test_conflicting_feeds_from_same_provider_are_not_double_counted(tmp_path):
    store = CrossMarketEventStore(tmp_path / 'provider-conflict.sqlite')
    add_series(store, provider='broker-a', feed='cfd-up', prices=('2000', '2002'))
    add_series(store, provider='broker-a', feed='cfd-down', prices=('2010', '2008'))
    add_series(store, provider='spot-b', feed='spot', market_type='spot_otc',
               prices=('2050', '2052'))
    features = build(store, [
        ReplayStream('broker-a', 'cfd-up'), ReplayStream('broker-a', 'cfd-down'),
        ReplayStream('spot-b', 'spot'),
    ])
    assert features.xauusd_agreement.status == 'INSUFFICIENT_INDEPENDENT_SOURCES'
    assert features.xauusd_agreement.independent_provider_count == 1
    assert features.xauusd_agreement.excluded_provider_count == 1


def test_alignment_tolerances_must_be_finite_and_non_negative(tmp_path):
    store = CrossMarketEventStore(tmp_path / 'bad-tolerance.sqlite')
    add_series(store, provider='broker-a', feed='cfd')
    replay = CrossMarketArchiveReplayer(store).replay(
        [ReplayStream('broker-a', 'cfd')],
        event_time=T0 + timedelta(seconds=10), availability_time=T0 + timedelta(seconds=10, milliseconds=200),
        lookback=timedelta(seconds=10), max_source_age=timedelta(seconds=5),
        max_receive_age=timedelta(seconds=5),
    )
    with pytest.raises(ValueError, match='finite and non-negative'):
        CrossMarketFeatureBuilder().build(replay, max_window_start_lag_seconds=float('nan'))
    with pytest.raises(ValueError, match='finite and non-negative'):
        CrossMarketFeatureBuilder().build(replay, max_end_skew_seconds=-1)

def test_small_negative_window_start_lag_is_accepted_when_windows_overlap(tmp_path):
    store = CrossMarketEventStore(tmp_path / "negative-start-lag.sqlite")
    add_series(store, provider="broker-a", feed="cfd", seconds=(0, 10))
    add_series(store, provider="spot-b", feed="spot", market_type="spot_otc",
               prices=("2050", "2052"), seconds=(0, 10))
    replay = CrossMarketArchiveReplayer(store).replay(
        [ReplayStream("broker-a", "cfd"), ReplayStream("spot-b", "spot")],
        event_time=T0 + timedelta(seconds=11),
        availability_time=T0 + timedelta(seconds=11, milliseconds=200),
        lookback=timedelta(seconds=10),
        max_source_age=timedelta(seconds=5), max_receive_age=timedelta(seconds=5),
    )
    features = CrossMarketFeatureBuilder().build(replay, max_window_start_lag_seconds=2)
    assert all(source.window_start_lag_seconds == -1 for source in features.sources)
    assert features.xauusd_agreement.status == "READY"
    assert features.xauusd_agreement.independent_provider_count == 2


def test_mutually_aligned_but_old_windows_do_not_vote_on_current_decision(tmp_path):
    store = CrossMarketEventStore(tmp_path / "old-aligned-windows.sqlite")
    add_series(store, provider="broker-a", feed="cfd", seconds=(0, 8))
    add_series(store, provider="spot-b", feed="spot", market_type="spot_otc",
               prices=("2050", "2052"), seconds=(0, 8))
    replay = CrossMarketArchiveReplayer(store).replay(
        [ReplayStream("broker-a", "cfd"), ReplayStream("spot-b", "spot")],
        event_time=T0 + timedelta(seconds=10),
        availability_time=T0 + timedelta(seconds=10, milliseconds=200),
        lookback=timedelta(seconds=10),
        max_source_age=timedelta(seconds=5), max_receive_age=timedelta(seconds=5),
    )
    features = CrossMarketFeatureBuilder().build(replay, max_end_skew_seconds=1)
    assert all(source.window_end_age_seconds == 2 for source in features.sources)
    assert features.xauusd_agreement.status == "WINDOWS_NOT_ALIGNED"
    assert features.xauusd_agreement.direction == "INSUFFICIENT"
    assert features.xauusd_agreement.independent_provider_count == 0
