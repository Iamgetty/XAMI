from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from app.data.cross_market_event_store import CrossMarketEventStore
from app.intelligence.cross_market import GoldMarketObservation
from app.intelligence.cross_market_features import CrossMarketFeatureBuilder
from app.intelligence.cross_market_replay import CrossMarketArchiveReplayer, ReplayStream
from app.intelligence.cross_market_shadow_bridge import CrossMarketShadowDecisionBridge
from app.intelligence.decision_engine import DecisionSnapshot

UTC = timezone.utc
T0 = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


def features(tmp_path):
    store = CrossMarketEventStore(tmp_path / "bridge.sqlite")
    for provider, feed, market_type, prices in (
        ("broker-a", "cfd", "broker_cfd", ("2000", "2002")),
        ("spot-b", "spot", "spot_otc", ("2050", "2052")),
    ):
        for index, second in enumerate((0, 10)):
            at = T0 + timedelta(seconds=second)
            observation = GoldMarketObservation(
                provider=provider, feed_id=feed, instrument="XAUUSD", market_type=market_type,
                source_timestamp=at, received_at=at + timedelta(milliseconds=100),
                bid=prices[index], ask=str(float(prices[index]) + 0.1),
                currency="USD", quote_unit="USD/oz",
                rights_status="research_approved", rights_evidence_ref="synthetic-test-only",
            )
            store.append(observation, payload=f"{provider}-{index}".encode())
    replay = CrossMarketArchiveReplayer(store).replay(
        [ReplayStream("broker-a", "cfd"), ReplayStream("spot-b", "spot")],
        event_time=T0 + timedelta(seconds=10),
        availability_time=T0 + timedelta(seconds=10, milliseconds=200),
        lookback=timedelta(seconds=10),
        max_source_age=timedelta(seconds=5), max_receive_age=timedelta(seconds=5),
    )
    return CrossMarketFeatureBuilder().build(replay)


def decision(action="BUY"):
    return DecisionSnapshot(
        observed_at=T0 + timedelta(seconds=10), source="exness:XAUUSDm", action=action,
        reason="synthetic paper decision", score=1.0, short_momentum_bps=4.0,
        long_momentum_bps=9.0, short_persistence=0.8, long_persistence=0.7,
        acceleration_bps=0.0, volatility_bps=1.0, range_expansion=1.0,
        structure="UP", reversal_risk="LOW", breakout="NONE", breakout_level=None,
        spread_bps=1.0, regime="TREND", ready=True,
    )


@pytest.mark.parametrize("action", ["BUY", "SELL", "NO_TRADE"])
def test_shadow_bridge_preserves_existing_decision_action(tmp_path, action):
    original = decision(action)
    enriched = CrossMarketShadowDecisionBridge.attach(original, features(tmp_path))
    assert enriched.decision is original
    assert enriched.action == action
    assert enriched.decision.action == action
    assert enriched.shadow_only is True
    assert enriched.cross_market.diagnostic_only is True


def test_shadow_bridge_requires_matching_event_time(tmp_path):
    original = replace(decision(), observed_at=T0 + timedelta(seconds=11))
    with pytest.raises(ValueError, match="must match"):
        CrossMarketShadowDecisionBridge.attach(original, features(tmp_path))


def test_shadow_bridge_does_not_assume_event_and_availability_clocks_order(tmp_path):
    context = replace(features(tmp_path), availability_time=T0 + timedelta(seconds=9))
    enriched = CrossMarketShadowDecisionBridge.attach(decision(), context)
    assert enriched.cross_market.availability_time < enriched.cross_market.event_time


def test_shadow_bridge_rejects_unexpected_decision_or_context_type(tmp_path):
    context = features(tmp_path)
    with pytest.raises(TypeError, match="DecisionSnapshot"):
        CrossMarketShadowDecisionBridge.attach(object(), context)
    with pytest.raises(TypeError, match="CrossMarketFeatureSnapshot"):
        CrossMarketShadowDecisionBridge.attach(decision(), object())