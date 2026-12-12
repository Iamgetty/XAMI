"""Build one causal, diagnostic feature view from the unified research archive.

The builder composes existing domain-specific feature engines. ETF share prices,
futures contracts, macro drivers and XAUUSD remain separate typed domains; no
cross-domain price arithmetic or trading action is produced here.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Iterable, Mapping

from app.intelligence.cross_market_features import (
    CrossMarketFeatureBuilder,
    CrossMarketFeatureSnapshot,
)
from app.intelligence.etf_sessions import ETFSessions, ETFSessionSnapshot
from app.intelligence.gold_futures_curve import (
    GoldFuturesCurve,
    GoldFuturesCurveSnapshot,
)
from app.intelligence.macro_driver_context import MacroDriverSnapshot
from app.intelligence.macro_event_context import (
    MacroEventCalendar,
    MacroEventSnapshot,
)
from app.intelligence.cross_market_volatility import (
    CrossMarketVolatilityAnalyzer,
    CrossMarketVolatilitySnapshot,
)
from app.intelligence.cross_market_lead_lag import (
    CrossMarketLeadLagAnalyzer,
    CrossMarketLeadLagSnapshot,
)
from app.intelligence.research_archive_bundle import (
    ResearchArchiveBundle,
    ResearchArchiveSnapshot,
    ReplayStream,
)


@dataclass(frozen=True, slots=True)
class ResearchContextFeatures:
    """One causal feature result; all sub-features remain diagnostic-only."""

    gold: CrossMarketFeatureSnapshot
    macro_drivers: MacroDriverSnapshot
    macro_calendar: MacroEventSnapshot
    etfs: tuple[ETFSessionSnapshot, ...]
    futures: tuple[GoldFuturesCurveSnapshot, ...]
    volatility: CrossMarketVolatilitySnapshot
    lead_lag: CrossMarketLeadLagSnapshot
    diagnostic_only: bool = True


class ResearchContextFeatureBuilder:
    """Compose domain feature engines at the bundle's shared decision cutoffs."""

    VERSION = "research-context-v1"

    def __init__(
        self,
        *,
        gold_builder: CrossMarketFeatureBuilder | None = None,
        macro_calendar: MacroEventCalendar | None = None,
        etf_max_quote_age_seconds: float = 120.0,
        futures_roll_window: timedelta = timedelta(days=10),
        futures_max_quote_age: timedelta = timedelta(seconds=5),
        futures_max_pair_skew: timedelta = timedelta(seconds=2),
        volatility_analyzer: CrossMarketVolatilityAnalyzer | None = None,
        lead_lag_analyzer: CrossMarketLeadLagAnalyzer | None = None,
    ) -> None:
        self.gold_builder = gold_builder or CrossMarketFeatureBuilder()
        self.macro_calendar = macro_calendar or MacroEventCalendar()
        self.etf_max_quote_age_seconds = etf_max_quote_age_seconds
        self.futures_roll_window = futures_roll_window
        self.futures_max_quote_age = futures_max_quote_age
        self.futures_max_pair_skew = futures_max_pair_skew
        self.volatility_analyzer = volatility_analyzer or CrossMarketVolatilityAnalyzer()
        self.lead_lag_analyzer = lead_lag_analyzer or CrossMarketLeadLagAnalyzer()

    def build(
        self,
        archive: ResearchArchiveSnapshot,
        *,
        macro_lookback: timedelta = timedelta(minutes=15),
        macro_max_source_age: timedelta = timedelta(minutes=5),
        macro_max_receive_age: timedelta = timedelta(minutes=5),
        macro_min_observations: int = 2,
        etf_lookback_seconds: float = 86_400.0,
        max_etf_streams: int = 64,
        max_futures_markets: int = 32,
        max_gold_window_start_lag_seconds: float = 2.0,
        max_gold_end_skew_seconds: float = 1.0,
    ) -> ResearchContextFeatures:
        if not isinstance(archive, ResearchArchiveSnapshot):
            raise TypeError("archive must be a ResearchArchiveSnapshot")
        for name, value in (("max_etf_streams", max_etf_streams),
                            ("max_futures_markets", max_futures_markets)):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive integer")

        event_time = archive.event_time
        availability_time = archive.availability_time
        gold = self.gold_builder.build(
            archive.gold,
            max_window_start_lag_seconds=max_gold_window_start_lag_seconds,
            max_end_skew_seconds=max_gold_end_skew_seconds,
        )
        macro = archive.macro_drivers.snapshot(
            event_time=event_time,
            availability_time=availability_time,
            lookback=macro_lookback,
            max_source_age=macro_max_source_age,
            max_receive_age=macro_max_receive_age,
            min_observations=macro_min_observations,
        )
        calendar = self.macro_calendar.snapshot(
            archive.macro_calendar_events,
            event_time=event_time,
            availability_time=availability_time,
        )

        etf_groups = {}
        for quote in archive.etf_quotes:
            key = (quote.provider, quote.feed_id, quote.instrument)
            etf_groups.setdefault(key, []).append(quote)
        if len(etf_groups) > max_etf_streams:
            raise ValueError("ETF feature stream count exceeds configured capacity")
        etfs = []
        for key, quotes in sorted(etf_groups.items()):
            session_ids = {quote.session_id for quote in quotes if quote.session_id}
            quote_sessions = tuple(
                session for session in archive.etf_sessions
                if session.session_id in session_ids
            )
            if len(session_ids) != len(quote_sessions):
                raise ValueError("ETF quote is missing its exact archived exchange session")
            etfs.append(ETFSessions(
                max_quote_age_seconds=self.etf_max_quote_age_seconds
            ).snapshot(
                quotes, quote_sessions,
                event_time=event_time,
                availability_time=availability_time,
                lookback_seconds=etf_lookback_seconds,
            ))

        futures_groups = {}
        for quote in archive.futures_quotes:
            futures_groups.setdefault((quote.provider, quote.instrument), []).append(quote)
        if len(futures_groups) > max_futures_markets:
            raise ValueError("futures market count exceeds configured capacity")
        futures = []
        for (provider, instrument), quotes in sorted(futures_groups.items()):
            contracts = tuple(
                contract for contract in archive.futures_contracts
                if contract.provider == provider and contract.instrument == instrument
            )
            if not contracts:
                raise ValueError("futures quotes have no matching provider/instrument contracts")
            curve = GoldFuturesCurve(
                contracts,
                roll_window=self.futures_roll_window,
                max_quote_age=self.futures_max_quote_age,
                max_pair_skew=self.futures_max_pair_skew,
            )
            futures.append(curve.snapshot(
                quotes, event_time=event_time, availability_time=availability_time
            ))

        eligible_gold = getattr(archive.gold, "eligible_observations", ())
        volatility = self.volatility_analyzer.analyze(
            eligible_gold, event_time=event_time, availability_time=availability_time,
        )
        lead_lag = self.lead_lag_analyzer.analyze(
            eligible_gold, event_time=event_time, availability_time=availability_time,
        )

        return ResearchContextFeatures(
            gold=gold,
            macro_drivers=macro,
            macro_calendar=calendar,
            etfs=tuple(etfs),
            futures=tuple(futures),
            volatility=volatility,
            lead_lag=lead_lag,
        )


@dataclass(frozen=True, slots=True)
class ResearchContextRun:
    """Result of one archive replay plus diagnostic feature composition."""

    archive: ResearchArchiveSnapshot
    features: ResearchContextFeatures
    diagnostic_only: bool = True


class ResearchContextPipeline:
    """Run the unified causal archive replay and feature composition together.

    This orchestration layer remains read-only. It has no provider polling,
    archive mutation, signal generation, model promotion or order execution.
    """

    def __init__(
        self,
        *,
        archive_bundle: ResearchArchiveBundle,
        feature_builder: ResearchContextFeatureBuilder | None = None,
    ) -> None:
        self.archive_bundle = archive_bundle
        self.feature_builder = feature_builder or ResearchContextFeatureBuilder()

    def run(
        self,
        streams: Iterable[ReplayStream],
        *,
        event_time: datetime,
        availability_time: datetime,
        replay_options: Mapping[str, object] | None = None,
        feature_options: Mapping[str, object] | None = None,
    ) -> ResearchContextRun:
        archive = self.archive_bundle.replay(
            streams,
            event_time=event_time,
            availability_time=availability_time,
            **dict(replay_options or {}),
        )
        features = self.feature_builder.build(
            archive,
            **dict(feature_options or {}),
        )
        return ResearchContextRun(archive=archive, features=features)
