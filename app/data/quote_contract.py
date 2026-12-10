"""Provider-neutral XAUUSD quote contract.

Offline boundary only: no network clients, credentials, SDKs, persistence or execution.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Mapping, Protocol, Any

from app.models import Tick


def _aware_utc(value: datetime, field_name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware")
    return value.astimezone(timezone.utc)


def _positive_price(value: Decimal | str | int | float, field_name: str) -> Decimal:
    try:
        price = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{field_name} must be a valid decimal") from exc
    if not price.is_finite() or price <= 0:
        raise ValueError(f"{field_name} must be finite and greater than zero")
    return price


@dataclass(frozen=True, slots=True)
class NormalizedQuote:
    """Provider-specific XAUUSD observation with provenance intact.

    The instrument identity is exact: futures and other gold benchmarks are not
    silently mapped into spot XAUUSD. Preserve original source files/events in a
    separate immutable raw store when one is implemented.
    """
    provider: str
    feed_id: str
    instrument: str
    source_timestamp: datetime
    bid: Decimal | str | int | float
    ask: Decimal | str | int | float
    received_at: datetime | None = None
    sequence_id: str | None = None
    bid_size: Decimal | str | int | float | None = None
    ask_size: Decimal | str | int | float | None = None
    size_semantics: str | None = None
    raw_payload: Mapping[str, Any] | None = None

    def __post_init__(self) -> None:
        if not self.provider.strip() or not self.feed_id.strip():
            raise ValueError("provider and feed_id are required")
        if self.instrument != "XAUUSD":
            raise ValueError("instrument must be exactly XAUUSD; do not coerce other gold instruments")
        object.__setattr__(self, "source_timestamp", _aware_utc(self.source_timestamp, "source_timestamp"))
        if self.received_at is not None:
            object.__setattr__(self, "received_at", _aware_utc(self.received_at, "received_at"))
        bid = _positive_price(self.bid, "bid")
        ask = _positive_price(self.ask, "ask")
        if ask < bid:
            raise ValueError("ask must be greater than or equal to bid")
        object.__setattr__(self, "bid", bid)
        object.__setattr__(self, "ask", ask)

        for field_name in ("bid_size", "ask_size"):
            raw_size = getattr(self, field_name)
            if raw_size is not None:
                try:
                    size = Decimal(str(raw_size))
                except (InvalidOperation, ValueError) as exc:
                    raise ValueError(f"{field_name} must be a valid decimal") from exc
                if not size.is_finite() or size < 0:
                    raise ValueError(f"{field_name} must be finite and non-negative")
                object.__setattr__(self, field_name, size)

        if (self.bid_size is not None or self.ask_size is not None) and not (self.size_semantics or "").strip():
            raise ValueError("size_semantics is required when quote-size fields are present")

    @property
    def source_id(self) -> str:
        return f"{self.provider}:{self.feed_id}"

    @property
    def spread(self) -> Decimal:
        return self.ask - self.bid

    @property
    def midpoint(self) -> Decimal:
        return (self.bid + self.ask) / Decimal("2")

    def to_tick(self) -> Tick:
        """Convert to the existing causal research contract, retaining source identity."""
        return Tick(
            symbol="XAUUSD",
            timestamp=self.source_timestamp,
            bid=float(self.bid),
            ask=float(self.ask),
            source=self.source_id,
        )


class QuoteAdapter(Protocol):
    """Provider-specific adapters implement this boundary; none ship yet."""
    provider: str
    feed_id: str

    def normalize(self, payload: Mapping[str, Any]) -> NormalizedQuote:
        """Return one validated XAUUSD quote or raise a descriptive error."""
        ...
