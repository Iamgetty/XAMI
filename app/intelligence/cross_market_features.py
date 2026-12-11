"""Shadow-only, provenance-preserving cross-market features for XAUUSD.

No absolute prices are compared across instruments. The only directional
agreement diagnostic is between independent USD/oz XAUUSD CFD and spot streams.
Futures and ETFs remain separate contextual observations.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal

from app.intelligence.cross_market_replay import CrossMarketReplayResult


AgreementStatus = Literal["READY", "INSUFFICIENT_INDEPENDENT_SOURCES"]
AgreementDirection = Literal["UP", "DOWN", "MIXED", "INSUFFICIENT"]


def _utc(value: datetime, name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware")
    return value.astimezone(timezone.utc)


@dataclass(frozen=True, slots=True)
class CrossMarketSourceFeature:
    provider: str
    feed_id: str
    instrument: str
    market_type: str
    contract_month: str | None
    currency: str
    quote_unit: str
    status: str
    change_bps: float | None
    spread_bps: float | None
    source_age_seconds: float | None
    receive_age_seconds: float | None
    observation_count: int
    observed_at: datetime | None
    received_at: datetime | None
    source_event_ids: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class XAUUSDCrossMarketAgreement:
    status: AgreementStatus
    direction: AgreementDirection
    independent_provider_count: int
    positive_provider_count: int
    negative_provider_count: int
    neutral_provider_count: int
    excluded_provider_count: int


@dataclass(frozen=True, slots=True)
class CrossMarketFeatureSnapshot:
    feature_version: str
    event_time: datetime
    availability_time: datetime
    sources: tuple[CrossMarketSourceFeature, ...]
    xauusd_agreement: XAUUSDCrossMarketAgreement
    diagnostic_only: Literal[True] = True


class CrossMarketFeatureBuilder:
    """Build auditable shadow features without changing the decision action."""

    VERSION = "cross-market-gold-v1"

    def build(
        self,
        replay: CrossMarketReplayResult,
        *,
        event_time: datetime,
        availability_time: datetime,
    ) -> CrossMarketFeatureSnapshot:
        event_time = _utc(event_time, "event_time")
        availability_time = _utc(availability_time, "availability_time")
        lineage_by_key = {}
        for item in replay.state_lineage:
            key = (item.provider, item.feed_id, item.instrument, item.market_type, item.contract_month)
            if key in lineage_by_key:
                raise ValueError("replay contains duplicate state lineage identity")
            lineage_by_key[key] = item.event_ids

        sources = []
        for state in replay.states:
            key = (state.provider, state.feed_id, state.instrument, state.market_type, state.contract_month)
            event_ids = lineage_by_key.pop(key, None)
            if event_ids is None:
                raise ValueError("replay state is missing exact source-event lineage")
            sources.append(CrossMarketSourceFeature(
                provider=state.provider,
                feed_id=state.feed_id,
                instrument=state.instrument,
                market_type=state.market_type,
                contract_month=state.contract_month,
                currency=state.currency,
                quote_unit=state.quote_unit,
                status=state.status,
                change_bps=state.change_bps,
                spread_bps=state.spread_bps,
                source_age_seconds=state.source_age.total_seconds() if state.source_age is not None else None,
                receive_age_seconds=state.receive_age.total_seconds() if state.receive_age is not None else None,
                observation_count=state.observation_count,
                observed_at=state.observed_at,
                received_at=state.received_at,
                source_event_ids=event_ids,
            ))
        if lineage_by_key:
            raise ValueError("replay contains lineage without a corresponding market state")

        provider_directions: dict[str, set[int]] = {}
        for source in sources:
            if (source.status != "READY" or source.change_bps is None
                    or source.instrument.upper() != "XAUUSD"
                    or source.market_type not in ("broker_cfd", "spot_otc")
                    or source.currency.upper() != "USD"
                    or source.quote_unit != "USD/oz"):
                continue
            direction = 1 if source.change_bps > 0 else -1 if source.change_bps < 0 else 0
            provider_directions.setdefault(source.provider, set()).add(direction)

        positive = negative = neutral = excluded = 0
        for directions in provider_directions.values():
            if len(directions) != 1:
                excluded += 1
                continue
            direction = next(iter(directions))
            if direction > 0:
                positive += 1
            elif direction < 0:
                negative += 1
            else:
                neutral += 1
        independent = positive + negative + neutral
        if independent < 2:
            agreement = XAUUSDCrossMarketAgreement(
                status="INSUFFICIENT_INDEPENDENT_SOURCES", direction="INSUFFICIENT",
                independent_provider_count=independent, positive_provider_count=positive,
                negative_provider_count=negative, neutral_provider_count=neutral,
                excluded_provider_count=excluded,
            )
        else:
            direction: AgreementDirection
            if positive > negative:
                direction = "UP"
            elif negative > positive:
                direction = "DOWN"
            else:
                direction = "MIXED"
            agreement = XAUUSDCrossMarketAgreement(
                status="READY", direction=direction, independent_provider_count=independent,
                positive_provider_count=positive, negative_provider_count=negative,
                neutral_provider_count=neutral, excluded_provider_count=excluded,
            )
        return CrossMarketFeatureSnapshot(
            feature_version=self.VERSION, event_time=event_time, availability_time=availability_time,
            sources=tuple(sources), xauusd_agreement=agreement,
        )
