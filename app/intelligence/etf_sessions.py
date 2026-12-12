"""Session-aware, corporate-action-aware ETF diagnostics.

Exchange sessions and adjustment factors are explicit, evidence-backed inputs.
This module does not infer exchange calendars, manufacture adjusted prices, or
allow ETF share prices to vote in XAUUSD directional agreement.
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
class ETFExchangeSession:
    session_id: str
    opens_at: datetime
    closes_at: datetime
    calendar_evidence_ref: str

    def __post_init__(self) -> None:
        for value, name in ((self.session_id, "session_id"),
                            (self.calendar_evidence_ref, "calendar_evidence_ref")):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} is required")
        object.__setattr__(self, "opens_at", _utc(self.opens_at, "opens_at"))
        object.__setattr__(self, "closes_at", _utc(self.closes_at, "closes_at"))
        if self.closes_at <= self.opens_at:
            raise ValueError("session close must be after session open")


@dataclass(frozen=True, slots=True)
class ETFQuote:
    provider: str
    feed_id: str
    instrument: str
    source_timestamp: datetime
    received_at: datetime
    bid: Decimal | str | int | float
    ask: Decimal | str | int | float
    currency: str
    quote_unit: str
    adjustment_factor: Decimal | str | int | float
    adjustment_evidence_ref: str
    rights_status: Literal["research_approved", "commercial_approved"]
    rights_evidence_ref: str
    session_id: str | None = None

    def __post_init__(self) -> None:
        for value, name in (
            (self.provider, "provider"), (self.feed_id, "feed_id"),
            (self.instrument, "instrument"), (self.currency, "currency"),
            (self.quote_unit, "quote_unit"),
            (self.adjustment_evidence_ref, "adjustment_evidence_ref"),
            (self.rights_evidence_ref, "rights_evidence_ref"),
        ):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} is required")
        if len(self.currency) != 3:
            raise ValueError("currency must be a three-letter code")
        if self.rights_status not in ("research_approved", "commercial_approved"):
            raise PermissionError("ETF research requires approved data rights")
        object.__setattr__(self, "source_timestamp", _utc(self.source_timestamp, "source_timestamp"))
        object.__setattr__(self, "received_at", _utc(self.received_at, "received_at"))
        bid, ask = _positive(self.bid, "bid"), _positive(self.ask, "ask")
        if ask < bid:
            raise ValueError("ask must be greater than or equal to bid")
        object.__setattr__(self, "bid", bid)
        object.__setattr__(self, "ask", ask)
        object.__setattr__(self, "adjustment_factor",
                           _positive(self.adjustment_factor, "adjustment_factor"))

    @property
    def midpoint(self) -> Decimal:
        return (self.bid + self.ask) / Decimal("2")

    @property
    def adjusted_midpoint(self) -> Decimal:
        return self.midpoint * self.adjustment_factor


@dataclass(frozen=True, slots=True)
class ETFSessionSnapshot:
    provider: str
    feed_id: str
    instrument: str
    currency: str
    quote_unit: str
    event_time: datetime
    availability_time: datetime
    session_id: str | None
    session_status: Literal["OPEN", "PRE_MARKET", "POST_MARKET", "CLOSED", "NO_SESSION"]
    quote_status: Literal["READY", "STALE", "NO_DATA", "OUTSIDE_SESSION"]
    raw_mid: float | None
    adjusted_mid: float | None
    adjusted_change_bps: float | None
    source_age_seconds: float | None
    receive_age_seconds: float | None
    adjustment_factor: float | None
    diagnostic_only: Literal[True] = True


class ETFSessions:
    """Build one ETF stream snapshot from explicit sessions and adjusted quotes."""

    def __init__(self, *, max_quote_age_seconds: float = 120.0) -> None:
        if (isinstance(max_quote_age_seconds, bool)
                or not isinstance(max_quote_age_seconds, (int, float))
                or max_quote_age_seconds <= 0):
            raise ValueError("max_quote_age_seconds must be positive")
        self.max_quote_age_seconds = float(max_quote_age_seconds)

    def snapshot(self, quotes: tuple[ETFQuote, ...] | list[ETFQuote],
                 sessions: tuple[ETFExchangeSession, ...] | list[ETFExchangeSession],
                 *, event_time: datetime, availability_time: datetime,
                 lookback_seconds: float = 86400.0) -> ETFSessionSnapshot:
        event_time = _utc(event_time, "event_time")
        availability_time = _utc(availability_time, "availability_time")
        if availability_time < event_time:
            raise ValueError("availability_time cannot precede event_time")
        if (isinstance(lookback_seconds, bool) or not isinstance(lookback_seconds, (int, float))
                or lookback_seconds <= 0):
            raise ValueError("lookback_seconds must be positive")
        ordered_sessions = sorted(sessions, key=lambda item: item.opens_at)
        if any(a.closes_at > b.opens_at for a, b in zip(ordered_sessions, ordered_sessions[1:])):
            raise ValueError("exchange sessions cannot overlap")
        current = next((item for item in ordered_sessions
                        if item.opens_at <= event_time < item.closes_at), None)
        if current:
            session_status = "OPEN"
        else:
            previous = [item for item in ordered_sessions if item.closes_at <= event_time]
            upcoming = [item for item in ordered_sessions if item.opens_at > event_time]
            if previous and previous[-1].closes_at.date() == event_time.date():
                session_status = "POST_MARKET"
            elif upcoming and upcoming[0].opens_at.date() == event_time.date():
                session_status = "PRE_MARKET"
            elif ordered_sessions:
                session_status = "CLOSED"
            else:
                session_status = "NO_SESSION"

        if not quotes:
            return ETFSessionSnapshot("", "", "", "", "", event_time, availability_time,
                                      current.session_id if current else None, session_status,
                                      "NO_DATA", None, None, None, None, None, None)
        identity = {(q.provider, q.feed_id, q.instrument, q.currency, q.quote_unit) for q in quotes}
        if len(identity) != 1:
            raise ValueError("ETF snapshot accepts exactly one provider/feed/instrument/currency/unit stream")
        provider, feed_id, instrument, currency, quote_unit = next(iter(identity))
        eligible = []
        previous_source = None
        for quote in quotes:
            if quote.source_timestamp > event_time or quote.received_at > availability_time:
                continue
            if previous_source is not None and quote.source_timestamp <= previous_source:
                raise ValueError("ETF quotes must be strictly chronological")
            previous_source = quote.source_timestamp
            eligible.append(quote)
        eligible = [q for q in eligible if q.source_timestamp <= event_time]
        if current is None:
            return ETFSessionSnapshot(provider, feed_id, instrument, currency, quote_unit,
                                      event_time, availability_time, None, session_status,
                                      "OUTSIDE_SESSION", None, None, None, None, None, None)
        session_quotes = [q for q in eligible if current.opens_at <= q.source_timestamp < current.closes_at]
        if not session_quotes:
            return ETFSessionSnapshot(provider, feed_id, instrument, currency, quote_unit,
                                      event_time, availability_time, current.session_id, session_status,
                                      "NO_DATA", None, None, None, None, None, None)
        latest = session_quotes[-1]
        source_age = (event_time - latest.source_timestamp).total_seconds()
        receive_age = (availability_time - latest.received_at).total_seconds()
        if source_age > self.max_quote_age_seconds or receive_age > self.max_quote_age_seconds:
            return ETFSessionSnapshot(provider, feed_id, instrument, currency, quote_unit,
                                      event_time, availability_time, current.session_id, session_status,
                                      "STALE", float(latest.midpoint), float(latest.adjusted_midpoint),
                                      None, source_age, receive_age, float(latest.adjustment_factor))
        baseline_candidates = [q for q in session_quotes
                               if q.source_timestamp >= event_time - timedelta(seconds=lookback_seconds)]
        baseline = baseline_candidates[0] if baseline_candidates else None
        change = (float((latest.adjusted_midpoint / baseline.adjusted_midpoint - Decimal("1"))
                        * Decimal("10000")) if baseline and baseline.adjusted_midpoint > 0 else None)
        return ETFSessionSnapshot(provider, feed_id, instrument, currency, quote_unit,
                                  event_time, availability_time, current.session_id, session_status,
                                  "READY", float(latest.midpoint), float(latest.adjusted_midpoint),
                                  change, source_age, receive_age, float(latest.adjustment_factor))
