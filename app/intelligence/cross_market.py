"""Instrument-aware, rights-gated cross-market gold context.

This module computes independent return/freshness snapshots. It deliberately does
not merge CFD, spot, futures or ETF prices into one quote or send trade orders.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Literal


GoldMarketType = Literal["broker_cfd", "spot_otc", "gold_future", "gold_etf"]
RightsStatus = Literal["research_approved", "commercial_approved"]
SnapshotStatus = Literal["READY", "STALE", "WARMING_UP", "NO_DATA"]


def _utc(value: datetime, name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware")
    return value.astimezone(timezone.utc)


def _positive_decimal(value: Decimal | str | int | float, name: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{name} must be a valid decimal") from exc
    if not result.is_finite() or result <= 0:
        raise ValueError(f"{name} must be finite and greater than zero")
    return result


@dataclass(frozen=True, slots=True)
class GoldMarketObservation:
    """One approved, provider-specific gold-market bid/ask observation.

    Futures contracts and ETF shares retain their exact instrument identity.
    Returns are calculated within each stream; absolute prices are never compared
    across market types or instruments.
    """

    provider: str
    feed_id: str
    instrument: str
    market_type: GoldMarketType
    source_timestamp: datetime
    received_at: datetime
    bid: Decimal | str | int | float
    ask: Decimal | str | int | float
    currency: str
    quote_unit: str
    rights_status: RightsStatus
    rights_evidence_ref: str
    contract_month: str | None = None

    def __post_init__(self) -> None:
        for value, name in (
            (self.provider, "provider"),
            (self.feed_id, "feed_id"),
            (self.instrument, "instrument"),
            (self.currency, "currency"),
            (self.quote_unit, "quote_unit"),
            (self.rights_evidence_ref, "rights_evidence_ref"),
        ):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} is required")
        if self.market_type not in ("broker_cfd", "spot_otc", "gold_future", "gold_etf"):
            raise ValueError("unsupported gold market_type")
        if self.rights_status not in ("research_approved", "commercial_approved"):
            raise PermissionError("cross-market learning requires approved data rights")
        if self.market_type == "gold_future":
            if not isinstance(self.contract_month, str) or not self.contract_month.strip():
                raise ValueError("gold futures observations require an exact contract_month")
        elif self.contract_month is not None:
            raise ValueError("contract_month is only valid for gold_future observations")
        object.__setattr__(self, "source_timestamp", _utc(self.source_timestamp, "source_timestamp"))
        object.__setattr__(self, "received_at", _utc(self.received_at, "received_at"))
        bid = _positive_decimal(self.bid, "bid")
        ask = _positive_decimal(self.ask, "ask")
        if ask < bid:
            raise ValueError("ask must be greater than or equal to bid")
        object.__setattr__(self, "bid", bid)
        object.__setattr__(self, "ask", ask)
        if len(self.currency.strip()) != 3:
            raise ValueError("currency must be a three-letter code")

    @property
    def midpoint(self) -> Decimal:
        return (self.bid + self.ask) / Decimal("2")

    @property
    def spread_bps(self) -> float:
        return float((self.ask - self.bid) / self.midpoint * Decimal("10000"))

    @property
    def stream_key(self) -> tuple[str, str, str, str, str | None]:
        return (self.provider, self.feed_id, self.instrument, self.market_type, self.contract_month)


@dataclass(frozen=True, slots=True)
class GoldMarketState:
    provider: str
    feed_id: str
    instrument: str
    market_type: GoldMarketType
    contract_month: str | None
    currency: str
    quote_unit: str
    observed_at: datetime | None
    received_at: datetime | None
    mid: float | None
    spread_bps: float | None
    change_bps: float | None
    observation_count: int
    source_age: timedelta | None
    receive_age: timedelta | None
    status: SnapshotStatus


class CrossMarketGoldContext:
    """Bounded, independent streams for gold CFD/spot/futures/ETF context.

    Callers must instantiate/register this component only for feeds whose rights
    cover research/model development. A stream's stale state never gets carried
    forward as a fresh observation. No network adapter or persistence is implied.
    """

    def __init__(self, *, max_streams: int = 32, max_observations_per_stream: int = 20_000) -> None:
        if isinstance(max_streams, bool) or not isinstance(max_streams, int) or max_streams < 1:
            raise ValueError("max_streams must be a positive integer")
        if (isinstance(max_observations_per_stream, bool)
                or not isinstance(max_observations_per_stream, int)
                or max_observations_per_stream < 2):
            raise ValueError("max_observations_per_stream must be at least two")
        self.max_streams = max_streams
        self.max_observations_per_stream = max_observations_per_stream
        self._streams: dict[tuple[str, str, str, str, str | None], deque[GoldMarketObservation]] = {}

    @property
    def stream_count(self) -> int:
        return len(self._streams)

    def ingest(self, observation: GoldMarketObservation) -> None:
        if not isinstance(observation, GoldMarketObservation):
            raise TypeError("observation must be a GoldMarketObservation")
        key = observation.stream_key
        stream = self._streams.get(key)
        if stream is None:
            if len(self._streams) >= self.max_streams:
                raise RuntimeError("cross-market stream capacity reached; no stream was evicted")
            stream = deque(maxlen=self.max_observations_per_stream)
            self._streams[key] = stream
        if stream and observation.source_timestamp <= stream[-1].source_timestamp:
            raise ValueError("each provider/instrument stream must be strictly chronological")
        stream.append(observation)

    def snapshot(
        self,
        *,
        as_of: datetime,
        received_as_of: datetime | None = None,
        lookback: timedelta = timedelta(minutes=5),
        max_source_age: timedelta = timedelta(seconds=3),
        max_receive_age: timedelta = timedelta(seconds=3),
        min_observations: int = 2,
    ) -> tuple[GoldMarketState, ...]:
        # Event time and local availability time are separate clocks. For an
        # XAUUSD decision anchor, pass its source_timestamp as as_of and its
        # received_at as received_as_of; this prevents late-arriving or future
        # source observations from leaking into the historical decision.
        as_of = _utc(as_of, "as_of")
        received_as_of = _utc(received_as_of, "received_as_of") if received_as_of is not None else as_of
        if lookback <= timedelta(0) or max_source_age <= timedelta(0) or max_receive_age <= timedelta(0):
            raise ValueError("lookback and freshness limits must be positive")
        if isinstance(min_observations, bool) or not isinstance(min_observations, int) or min_observations < 2:
            raise ValueError("min_observations must be at least two")

        states: list[GoldMarketState] = []
        for key, stream in sorted(self._streams.items()):
            provider, feed_id, instrument, market_type, contract_month = key
            eligible = [
                item for item in stream
                if item.source_timestamp <= as_of and item.received_at <= received_as_of
            ]
            if not eligible:
                states.append(GoldMarketState(
                    provider, feed_id, instrument, market_type, contract_month,
                    stream[-1].currency, stream[-1].quote_unit, None, None, None,
                    None, None, 0, None, None, "NO_DATA",
                ))
                continue

            latest = eligible[-1]
            source_age = as_of - latest.source_timestamp
            receive_age = received_as_of - latest.received_at
            stale = source_age > max_source_age or receive_age > max_receive_age
            window_start = latest.source_timestamp - lookback
            window = [item for item in eligible if window_start <= item.source_timestamp <= latest.source_timestamp]
            change_bps = None
            status: SnapshotStatus
            if stale:
                status = "STALE"
            elif len(window) < min_observations or window[0].midpoint <= 0:
                status = "WARMING_UP"
            else:
                baseline = window[0].midpoint
                change_bps = float((latest.midpoint / baseline - Decimal("1")) * Decimal("10000"))
                status = "READY"

            states.append(GoldMarketState(
                provider=provider,
                feed_id=feed_id,
                instrument=instrument,
                market_type=market_type,  # type: ignore[arg-type]
                contract_month=contract_month,
                currency=latest.currency,
                quote_unit=latest.quote_unit,
                observed_at=latest.source_timestamp,
                received_at=latest.received_at,
                mid=float(latest.midpoint),
                spread_bps=latest.spread_bps,
                change_bps=change_bps,
                observation_count=len(window),
                source_age=source_age,
                receive_age=receive_age,
                status=status,
            ))
        return tuple(states)
