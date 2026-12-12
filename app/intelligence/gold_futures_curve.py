"""Explicit-contract COMEX gold futures curve and roll diagnostics.

No continuous-contract series is synthesized. Each contract remains separate;
calendar spreads are only computed for matching quote semantics and concurrent
observations. This module is diagnostic-only and cannot select a trade.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Literal


def _utc(value: datetime, name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware")
    return value.astimezone(timezone.utc)


def _positive(value: Decimal | str | int | float, name: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{name} must be a valid decimal") from exc
    if not result.is_finite() or result <= 0:
        raise ValueError(f"{name} must be finite and greater than zero")
    return result


@dataclass(frozen=True, slots=True)
class GoldFutureContract:
    instrument: str
    contract_month: str
    last_trade_at: datetime
    first_notice_at: datetime | None
    currency: str
    quote_unit: str
    tick_size: Decimal | str | int | float
    provider: str
    metadata_evidence_ref: str

    def __post_init__(self) -> None:
        for value, name in (
            (self.instrument, "instrument"), (self.contract_month, "contract_month"),
            (self.currency, "currency"), (self.quote_unit, "quote_unit"),
            (self.provider, "provider"), (self.metadata_evidence_ref, "metadata_evidence_ref"),
        ):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} is required")
        if len(self.currency) != 3:
            raise ValueError("currency must be a three-letter code")
        object.__setattr__(self, "last_trade_at", _utc(self.last_trade_at, "last_trade_at"))
        if self.first_notice_at is not None:
            object.__setattr__(self, "first_notice_at", _utc(self.first_notice_at, "first_notice_at"))
            if self.first_notice_at > self.last_trade_at:
                raise ValueError("first_notice_at cannot be after last_trade_at")
        object.__setattr__(self, "tick_size", _positive(self.tick_size, "tick_size"))


@dataclass(frozen=True, slots=True)
class GoldFutureQuote:
    provider: str
    instrument: str
    contract_month: str
    source_timestamp: datetime
    received_at: datetime
    bid: Decimal | str | int | float
    ask: Decimal | str | int | float
    currency: str
    quote_unit: str
    rights_status: Literal["research_approved", "commercial_approved"]
    rights_evidence_ref: str

    def __post_init__(self) -> None:
        for value, name in (
            (self.provider, "provider"), (self.instrument, "instrument"),
            (self.contract_month, "contract_month"), (self.currency, "currency"),
            (self.quote_unit, "quote_unit"), (self.rights_evidence_ref, "rights_evidence_ref"),
        ):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} is required")
        if self.rights_status not in ("research_approved", "commercial_approved"):
            raise PermissionError("futures research requires approved data rights")
        object.__setattr__(self, "source_timestamp", _utc(self.source_timestamp, "source_timestamp"))
        object.__setattr__(self, "received_at", _utc(self.received_at, "received_at"))
        bid, ask = _positive(self.bid, "bid"), _positive(self.ask, "ask")
        if ask < bid:
            raise ValueError("ask must be greater than or equal to bid")
        object.__setattr__(self, "bid", bid)
        object.__setattr__(self, "ask", ask)

    @property
    def midpoint(self) -> Decimal:
        return (self.bid + self.ask) / Decimal("2")


@dataclass(frozen=True, slots=True)
class FuturesContractState:
    provider: str
    instrument: str
    contract_month: str
    mid: float | None
    source_age_seconds: float | None
    receive_age_seconds: float | None
    days_to_last_trade: float
    days_to_first_notice: float | None
    roll_window_active: bool
    status: Literal["READY", "STALE", "NO_DATA", "EXPIRED", "FIRST_NOTICE_PASSED"]


@dataclass(frozen=True, slots=True)
class FuturesCalendarSpread:
    near_contract_month: str
    far_contract_month: str
    spread: float
    spread_ticks: float
    annualized_carry_percent: float | None
    source_skew_seconds: float
    status: Literal["READY", "NOT_COMPARABLE", "STALE"]


@dataclass(frozen=True, slots=True)
class GoldFuturesCurveSnapshot:
    event_time: datetime
    availability_time: datetime
    contracts: tuple[FuturesContractState, ...]
    calendar_spreads: tuple[FuturesCalendarSpread, ...]
    suggested_roll_pair: tuple[str, str] | None
    diagnostic_only: Literal[True] = True


class GoldFuturesCurve:
    """Build bounded, explicit-contract curve diagnostics at a decision timestamp."""

    def __init__(self, contracts: tuple[GoldFutureContract, ...] | list[GoldFutureContract],
                 *, roll_window: timedelta = timedelta(days=10),
                 max_quote_age: timedelta = timedelta(seconds=5),
                 max_pair_skew: timedelta = timedelta(seconds=2)) -> None:
        if not contracts:
            raise ValueError("at least one futures contract is required")
        if roll_window <= timedelta(0) or max_quote_age <= timedelta(0) or max_pair_skew < timedelta(0):
            raise ValueError("roll window and quote age must be positive; pair skew cannot be negative")
        keys = [(item.provider, item.instrument, item.contract_month) for item in contracts]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate futures contract identity")
        by_market: dict[tuple[str, str], list[GoldFutureContract]] = {}
        for item in contracts:
            by_market.setdefault((item.provider, item.instrument), []).append(item)
        for market_contracts in by_market.values():
            ordered_market = sorted(market_contracts, key=lambda item: item.last_trade_at)
            for previous, current in zip(ordered_market, ordered_market[1:]):
                if current.last_trade_at <= previous.last_trade_at:
                    raise ValueError("contract expiries must be strictly increasing within provider/instrument")
        self.contracts = tuple(sorted(
            contracts, key=lambda item: (item.last_trade_at, item.provider, item.instrument, item.contract_month)
        ))
        self.roll_window = roll_window
        self.max_quote_age = max_quote_age
        self.max_pair_skew = max_pair_skew

    def snapshot(self, quotes: tuple[GoldFutureQuote, ...] | list[GoldFutureQuote], *,
                 event_time: datetime, availability_time: datetime) -> GoldFuturesCurveSnapshot:
        event_time = _utc(event_time, "event_time")
        availability_time = _utc(availability_time, "availability_time")
        if availability_time < event_time:
            raise ValueError("availability_time cannot precede event_time")
        contract_map = {(c.provider, c.instrument, c.contract_month): c for c in self.contracts}
        latest: dict[tuple[str, str, str], GoldFutureQuote] = {}
        for quote in quotes:
            key = (quote.provider, quote.instrument, quote.contract_month)
            if key not in contract_map:
                raise ValueError("quote has no matching registered contract metadata")
            if quote.source_timestamp > event_time or quote.received_at > availability_time:
                continue
            prior = latest.get(key)
            if prior is not None and quote.source_timestamp <= prior.source_timestamp:
                raise ValueError("quotes must be strictly chronological within each contract")
            latest[key] = quote

        states = []
        usable: list[tuple[GoldFutureContract, GoldFutureQuote]] = []
        for contract in self.contracts:
            key = (contract.provider, contract.instrument, contract.contract_month)
            quote = latest.get(key)
            days_last = (contract.last_trade_at - event_time).total_seconds() / 86400
            days_notice = ((contract.first_notice_at - event_time).total_seconds() / 86400
                           if contract.first_notice_at else None)
            roll_trigger = contract.first_notice_at or contract.last_trade_at
            days_to_roll_trigger = (roll_trigger - event_time).total_seconds() / 86400
            roll_active = 0 <= days_to_roll_trigger <= self.roll_window.total_seconds() / 86400
            if days_last < 0:
                status = "EXPIRED"
            elif days_notice is not None and days_notice < 0:
                status = "FIRST_NOTICE_PASSED"
            elif quote is None:
                status = "NO_DATA"
            else:
                source_age = event_time - quote.source_timestamp
                receive_age = availability_time - quote.received_at
                if source_age > self.max_quote_age or receive_age > self.max_quote_age:
                    status = "STALE"
                else:
                    status = "READY"
                    usable.append((contract, quote))
            states.append(FuturesContractState(
                contract.provider, contract.instrument, contract.contract_month,
                float(quote.midpoint) if quote else None,
                (event_time - quote.source_timestamp).total_seconds() if quote else None,
                (availability_time - quote.received_at).total_seconds() if quote else None,
                days_last, days_notice, roll_active, status,
            ))

        spreads = []
        for index, (near_contract, near_quote) in enumerate(usable):
            for far_contract, far_quote in usable[index + 1:]:
                if (near_contract.currency != far_contract.currency
                    or near_contract.quote_unit != far_contract.quote_unit
                    or near_contract.provider != far_contract.provider
                    or near_quote.currency != far_quote.currency
                    or near_quote.quote_unit != far_quote.quote_unit):
                    spreads.append(FuturesCalendarSpread(
                        near_contract.contract_month, far_contract.contract_month,
                        0.0, 0.0, None, abs((near_quote.source_timestamp - far_quote.source_timestamp).total_seconds()),
                        "NOT_COMPARABLE",
                    ))
                    continue
                skew = abs((near_quote.source_timestamp - far_quote.source_timestamp).total_seconds())
                if skew > self.max_pair_skew.total_seconds():
                    spreads.append(FuturesCalendarSpread(
                        near_contract.contract_month, far_contract.contract_month,
                        0.0, 0.0, None, skew, "STALE",
                    ))
                    continue
                spread = far_quote.midpoint - near_quote.midpoint
                tick = max(near_contract.tick_size, far_contract.tick_size)
                days = (far_contract.last_trade_at - near_contract.last_trade_at).total_seconds() / 86400
                carry = (float(spread / near_quote.midpoint) * 36500 / days) if days > 0 else None
                spreads.append(FuturesCalendarSpread(
                    near_contract.contract_month, far_contract.contract_month,
                    float(spread), float(spread / tick), carry, skew, "READY",
                ))

        active = [state for state in states if state.roll_window_active and state.status == "READY"]
        suggested_pair = None
        if active:
            front = active[0]
            front_contract = next(c for c in self.contracts
                                  if c.provider == front.provider and c.instrument == front.instrument
                                  and c.contract_month == front.contract_month)
            candidate = next((state for state in states
                              if state.status == "READY" and state.provider == front.provider
                              and state.instrument == front.instrument
                              and state.contract_month != front.contract_month
                              and next(c for c in self.contracts
                                       if c.provider == state.provider and c.instrument == state.instrument
                                       and c.contract_month == state.contract_month).last_trade_at
                              > front_contract.last_trade_at), None)
            if candidate:
                suggested_pair = (front.contract_month, candidate.contract_month)

        return GoldFuturesCurveSnapshot(event_time, availability_time, tuple(states),
                                        tuple(spreads), suggested_pair)
