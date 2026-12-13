"""Shadow-only, provenance-preserving cross-market features for XAUUSD.

Returns are calculated within each exact stream. Cross-provider directional
agreement is computed only for aligned XAUUSD CFD/spot windows with matching
USD/oz quote semantics. Futures and ETFs remain separate contextual inputs.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from math import isfinite
from typing import Literal

from app.intelligence.cross_market_replay import (
    ContinuityGap,
    CrossMarketReplayResult,
    ReplayStream,
    SourceClockDiagnostics,
)


AgreementStatus = Literal["READY", "INSUFFICIENT_INDEPENDENT_SOURCES", "WINDOWS_NOT_ALIGNED"]
AgreementDirection = Literal["UP", "DOWN", "MIXED", "INSUFFICIENT"]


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
    aligned_change_bps: float | None
    spread_bps: float | None
    source_age_seconds: float | None
    receive_age_seconds: float | None
    window_start_lag_seconds: float | None
    window_end_age_seconds: float | None
    observation_count: int
    observed_at: datetime | None
    received_at: datetime | None
    source_event_ids: tuple[int, ...]
    clock_reference_status: str
    source_timestamp_regressions_in_archive_order: int
    receive_timestamp_regressions_in_archive_order: int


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
    source_clock_diagnostics: tuple[SourceClockDiagnostics, ...]
    continuity_gaps: tuple[ContinuityGap, ...]
    excluded_future_event_ids: tuple[int, ...]
    excluded_late_event_ids: tuple[int, ...]
    scanned_high_watermarks: tuple[tuple[ReplayStream, int], ...]
    diagnostic_only: Literal[True] = True


class CrossMarketFeatureBuilder:
    """Build auditable shadow features without changing the decision action."""

    VERSION = "cross-market-gold-v1"

    def build(
        self,
        replay: CrossMarketReplayResult,
        *,
        max_window_start_lag_seconds: float = 2.0,
        max_end_skew_seconds: float = 1.0,
    ) -> CrossMarketFeatureSnapshot:
        for value, name in (
            (max_window_start_lag_seconds, "max_window_start_lag_seconds"),
            (max_end_skew_seconds, "max_end_skew_seconds"),
        ):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value) or value < 0:
                raise ValueError(f"{name} must be finite and non-negative")
        lineage_by_key = {}
        for item in replay.state_lineage:
            key = (item.provider, item.feed_id, item.instrument, item.market_type, item.contract_month)
            if key in lineage_by_key:
                raise ValueError("replay contains duplicate state lineage identity")
            lineage_by_key[key] = item

        clock_by_key = {(item.provider, item.feed_id): item for item in replay.source_clock_diagnostics}
        sources = []
        for state in replay.states:
            key = (state.provider, state.feed_id, state.instrument, state.market_type, state.contract_month)
            lineage = lineage_by_key.pop(key, None)
            if lineage is None:
                raise ValueError("replay state is missing exact source-event lineage")
            aligned_change = None
            start_lag = end_age = None
            if lineage.first_mid is not None and lineage.last_mid is not None and lineage.first_event_at is not None and lineage.last_event_at is not None:
                aligned_change = float((lineage.last_mid / lineage.first_mid - 1) * 10_000)
                start_lag = (lineage.first_event_at - (replay.event_time - replay.lookback)).total_seconds()
                end_age = (replay.event_time - lineage.last_event_at).total_seconds()
            clock = clock_by_key.get((state.provider, state.feed_id))
            sources.append(CrossMarketSourceFeature(
                provider=state.provider, feed_id=state.feed_id, instrument=state.instrument,
                market_type=state.market_type, contract_month=state.contract_month,
                currency=state.currency, quote_unit=state.quote_unit, status=state.status,
                change_bps=state.change_bps, aligned_change_bps=aligned_change,
                spread_bps=state.spread_bps,
                source_age_seconds=state.source_age.total_seconds() if state.source_age is not None else None,
                receive_age_seconds=state.receive_age.total_seconds() if state.receive_age is not None else None,
                window_start_lag_seconds=start_lag, window_end_age_seconds=end_age,
                observation_count=state.observation_count, observed_at=state.observed_at,
                received_at=state.received_at, source_event_ids=lineage.event_ids,
                clock_reference_status=clock.clock_reference_status if clock else 'NOT_CALIBRATED',
                source_timestamp_regressions_in_archive_order=clock.source_timestamp_regressions_in_archive_order if clock else 0,
                receive_timestamp_regressions_in_archive_order=clock.receive_timestamp_regressions_in_archive_order if clock else 0,
            ))
        if lineage_by_key:
            raise ValueError("replay contains lineage without a corresponding market state")

        candidates = [
            source for source in sources
            if source.status == "READY" and source.aligned_change_bps is not None
            and source.instrument.upper() == "XAUUSD"
            and source.market_type in ("broker_cfd", "spot_otc")
            and source.currency.upper() == "USD" and source.quote_unit == "USD/oz"
            and source.window_start_lag_seconds is not None
            and abs(source.window_start_lag_seconds) <= max_window_start_lag_seconds
            and source.window_end_age_seconds is not None
            and source.window_end_age_seconds >= 0
        ]
        end_times = [source.observed_at for source in candidates if source.observed_at is not None]
        if (
            any(source.window_end_age_seconds > max_end_skew_seconds for source in candidates)
            or (len(end_times) >= 2 and (max(end_times) - min(end_times)).total_seconds() > max_end_skew_seconds)
        ):
            agreement = XAUUSDCrossMarketAgreement(
                status="WINDOWS_NOT_ALIGNED", direction="INSUFFICIENT",
                independent_provider_count=0, positive_provider_count=0,
                negative_provider_count=0, neutral_provider_count=0, excluded_provider_count=0,
            )
        else:
            provider_directions: dict[str, set[int]] = {}
            for source in candidates:
                direction = 1 if source.aligned_change_bps > 0 else -1 if source.aligned_change_bps < 0 else 0
                provider_directions.setdefault(source.provider.lower(), set()).add(direction)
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
            feature_version=self.VERSION, event_time=replay.event_time,
            availability_time=replay.availability_time, sources=tuple(sources),
            xauusd_agreement=agreement, source_clock_diagnostics=replay.source_clock_diagnostics,
            continuity_gaps=replay.continuity_gaps,
            excluded_future_event_ids=replay.excluded_future_event_ids,
            excluded_late_event_ids=replay.excluded_late_event_ids,
            scanned_high_watermarks=replay.scanned_high_watermarks,
        )
