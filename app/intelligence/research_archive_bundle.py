"""One causal read boundary over XAUUSD, macro, ETF and futures archives.

The bundle deliberately preserves each archive's native domain and units. It
aligns only the decision event-time and availability-time cutoffs; it does not
convert ETF share prices or futures contracts into spot/CFD prices, create a
continuous futures series, or turn diagnostics into trading signals.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable

from app.data.cross_market_instrument_archive import CrossMarketInstrumentArchive
from app.data.macro_context_archive import MacroContextArchive
from app.intelligence.cross_market_replay import (
    CrossMarketArchiveReplayer,
    CrossMarketReplayResult,
    ReplayStream,
)
from app.intelligence.etf_sessions import ETFExchangeSession, ETFQuote
from app.intelligence.gold_futures_curve import GoldFutureContract, GoldFutureQuote
from app.intelligence.macro_driver_context import MacroDriverContext
from app.intelligence.macro_event_context import MacroCalendarEvent


def _utc(value: datetime, name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware")
    return value.astimezone(timezone.utc)


@dataclass(frozen=True, slots=True)
class ResearchArchiveSnapshot:
    """Causal multi-domain snapshot; all components are diagnostic/research data."""

    event_time: datetime
    availability_time: datetime
    gold: CrossMarketReplayResult
    macro_drivers: MacroDriverContext
    macro_calendar_events: tuple[MacroCalendarEvent, ...]
    etf_quotes: tuple[ETFQuote, ...]
    etf_sessions: tuple[ETFExchangeSession, ...]
    futures_quotes: tuple[GoldFutureQuote, ...]
    futures_contracts: tuple[GoldFutureContract, ...]
    diagnostic_only: bool = True


class ResearchArchiveBundle:
    """Coordinate independent archive replayers at one causal decision cutoff.

    This is a read-only research boundary. It performs no provider requests,
    archive writes, model promotion, trade decision, or order execution.
    """

    def __init__(
        self,
        *,
        gold_replayer: CrossMarketArchiveReplayer,
        macro_archive: MacroContextArchive,
        instrument_archive: CrossMarketInstrumentArchive,
    ) -> None:
        self.gold_replayer = gold_replayer
        self.macro_archive = macro_archive
        self.instrument_archive = instrument_archive

    def replay(
        self,
        streams: Iterable[ReplayStream],
        *,
        event_time: datetime,
        availability_time: datetime,
        lookback: timedelta = timedelta(minutes=5),
        max_source_age: timedelta = timedelta(seconds=3),
        max_receive_age: timedelta = timedelta(seconds=3),
        min_gold_observations: int = 2,
        min_macro_observations: int = 2,
        max_gold_streams: int = 32,
        max_observations_per_stream: int = 20_000,
        max_macro_streams: int = 24,
        max_etf_rows: int = 100_000,
        max_futures_rows: int = 100_000,
        max_calendar_events: int = 500,
    ) -> ResearchArchiveSnapshot:
        event_time = _utc(event_time, "event_time")
        availability_time = _utc(availability_time, "availability_time")
        if lookback <= timedelta(0):
            raise ValueError("lookback must be positive")
        for name, value in (
            ("max_source_age", max_source_age),
            ("max_receive_age", max_receive_age),
        ):
            if value < timedelta(0):
                raise ValueError(f"{name} cannot be negative")
        for name, value in (
            ("max_observations_per_stream", max_observations_per_stream),
            ("max_gold_streams", max_gold_streams),
            ("max_macro_streams", max_macro_streams),
            ("max_etf_rows", max_etf_rows),
            ("max_futures_rows", max_futures_rows),
            ("max_calendar_events", max_calendar_events),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive integer")

        # Every archive receives the exact same two cutoffs. Each archive
        # retains its own schema, unit semantics, integrity and rights checks.
        gold = self.gold_replayer.replay(
            streams,
            event_time=event_time,
            availability_time=availability_time,
            lookback=lookback,
            max_source_age=max_source_age,
            max_receive_age=max_receive_age,
            min_observations=min_gold_observations,
            max_streams=max_gold_streams,
            max_observations_per_stream=max_observations_per_stream,
        )
        macro_drivers = self.macro_archive.load_driver_context(
            event_time=event_time,
            availability_time=availability_time,
            lookback=lookback,
            min_observations=min_macro_observations,
            max_streams=max_macro_streams,
            max_observations_per_stream=max_observations_per_stream,
        )
        calendar_events = self.macro_archive.load_calendar_events(
            availability_time=availability_time,
            max_events=max_calendar_events,
        )
        etf_quotes, etf_sessions = self.instrument_archive.load_etf(
            event_time=event_time,
            availability_time=availability_time,
            max_rows=max_etf_rows,
        )
        futures_quotes, futures_contracts = self.instrument_archive.load_futures(
            event_time=event_time,
            availability_time=availability_time,
            max_rows=max_futures_rows,
        )
        return ResearchArchiveSnapshot(
            event_time=event_time,
            availability_time=availability_time,
            gold=gold,
            macro_drivers=macro_drivers,
            macro_calendar_events=calendar_events,
            etf_quotes=etf_quotes,
            etf_sessions=etf_sessions,
            futures_quotes=futures_quotes,
            futures_contracts=futures_contracts,
        )
