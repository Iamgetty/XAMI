"""Read-only quote access through a locally running MetaTrader 5 terminal."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from numbers import Integral
from typing import Any, Callable

from app.data.quote_contract import NormalizedQuote


@dataclass(frozen=True, slots=True)
class MT5InstrumentSpecification:
    """Operator-verified contract identity required before mapping a broker suffix.

    Values must be copied from the authenticated terminal's symbol_info output
    and independently checked against the broker's instrument specification.
    """
    trade_contract_size: Decimal
    digits: int
    point: Decimal
    trade_tick_size: Decimal
    trade_tick_value: Decimal
    volume_min: Decimal
    volume_max: Decimal
    volume_step: Decimal
    currency_base: str
    currency_profit: str
    currency_margin: str
    trade_calc_mode: int
    trade_mode: int

    def __post_init__(self) -> None:
        decimal_fields = (
            "trade_contract_size", "point", "trade_tick_size", "trade_tick_value",
            "volume_min", "volume_max", "volume_step",
        )
        for name in decimal_fields:
            try:
                value = Decimal(str(getattr(self, name)))
            except (InvalidOperation, ValueError) as exc:
                raise ValueError(f"{name} must be a valid decimal") from exc
            if not value.is_finite() or value <= 0:
                raise ValueError(f"{name} must be finite and greater than zero")
            object.__setattr__(self, name, value)
        if not isinstance(self.digits, int) or isinstance(self.digits, bool) or self.digits < 0:
            raise ValueError("digits must be a non-negative integer")
        for name in ("trade_calc_mode", "trade_mode"):
            value = getattr(self, name)
            if not isinstance(value, int) or isinstance(value, bool):
                raise ValueError(f"{name} must be an integer")
        for name in ("currency_base", "currency_profit", "currency_margin"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-empty currency code")

    @classmethod
    def from_terminal_info(cls, info: Any) -> "MT5InstrumentSpecification":
        """Read all required contract fields; missing fields fail closed."""
        fields = (
            "trade_contract_size", "digits", "point", "trade_tick_size",
            "trade_tick_value", "volume_min", "volume_max", "volume_step",
            "currency_base", "currency_profit", "currency_margin",
            "trade_calc_mode", "trade_mode",
        )
        values = {}
        for name in fields:
            value = getattr(info, name, None)
            if value is None:
                raise RuntimeError(f"MT5 symbol metadata is missing required field {name}")
            values[name] = value
        try:
            return cls(**values)
        except (TypeError, ValueError) as exc:
            raise RuntimeError(f"MT5 symbol specification is invalid: {exc}") from exc


class MT5ReadOnlyQuoteSource:
    """Read XAUUSD quotes from an already-running MT5 terminal.

    A suffixed broker symbol is mapped to internal XAUUSD only when its complete
    contract specification exactly matches an operator-verified specification.
    This adapter never submits, modifies or cancels orders.
    """

    def __init__(
        self,
        mt5: Any,
        *,
        symbol: str = "XAUUSD",
        feed_id: str = "exness-mt5",
        clock: Callable[[], datetime] | None = None,
        verified_specification: MT5InstrumentSpecification | None = None,
    ) -> None:
        if not isinstance(symbol, str) or not symbol.strip():
            raise ValueError("broker symbol is required")
        if symbol != "XAUUSD" and verified_specification is None:
            raise ValueError("suffixed broker symbols require an explicitly verified instrument specification")
        if symbol == "XAUUSD" and verified_specification is not None:
            raise ValueError("verified_specification is only used when mapping a suffixed broker symbol")
        if not isinstance(feed_id, str) or not feed_id.strip():
            raise ValueError("feed_id is required")
        self.mt5 = mt5
        self.symbol = symbol
        self.feed_id = feed_id
        self.verified_specification = verified_specification
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def _ensure_symbol(self) -> None:
        info = self.mt5.symbol_info(self.symbol)
        if info is None:
            raise RuntimeError(f"MT5 does not expose symbol metadata for {self.symbol}")
        actual_name = getattr(info, "name", None)
        if actual_name != self.symbol:
            raise RuntimeError(
                f"MT5 symbol identity mismatch: expected {self.symbol}, received {actual_name!r}"
            )
        if self.verified_specification is not None:
            actual_specification = MT5InstrumentSpecification.from_terminal_info(info)
            if actual_specification != self.verified_specification:
                raise RuntimeError(
                    f"MT5 contract specification for {self.symbol} differs from the verified mapping"
                )
        if not self.mt5.symbol_select(self.symbol, True):
            raise RuntimeError(f"MT5 could not select {self.symbol} in Market Watch")

    def _received_at(self) -> datetime:
        received_at = self.clock()
        if received_at.tzinfo is None or received_at.utcoffset() is None:
            raise ValueError("clock must return a timezone-aware datetime")
        return received_at.astimezone(timezone.utc)

    @staticmethod
    def _field(tick: Any, name: str) -> Any:
        try:
            return tick[name]
        except (TypeError, KeyError, IndexError, ValueError):
            return getattr(tick, name, None)

    def _normalize_tick(self, tick: Any, received_at: datetime) -> NormalizedQuote:
        timestamp_ms = self._field(tick, "time_msc")
        if not isinstance(timestamp_ms, Integral) or isinstance(timestamp_ms, bool) or timestamp_ms <= 0:
            raise RuntimeError("MT5 tick is missing a valid millisecond source timestamp")
        timestamp_ms = int(timestamp_ms)
        source_timestamp = datetime.fromtimestamp(timestamp_ms // 1000, tz=timezone.utc).replace(
            microsecond=(timestamp_ms % 1000) * 1000
        )
        # These are structured fields exposed by the MT5 terminal bridge,
        # not original network-wire bytes. Tick volume is not global OTC volume.
        terminal_metadata = {
            "broker_symbol": self.symbol,
            "time_msc": timestamp_ms,
            "flags": self._field(tick, "flags"),
            "last": self._field(tick, "last"),
            "volume": self._field(tick, "volume"),
            "volume_real": self._field(tick, "volume_real"),
        }
        if self.verified_specification is not None:
            terminal_metadata["verified_instrument_specification"] = {
                name: str(getattr(self.verified_specification, name))
                for name in (
                    "trade_contract_size", "digits", "point", "trade_tick_size",
                    "trade_tick_value", "volume_min", "volume_max", "volume_step",
                    "currency_base", "currency_profit", "currency_margin",
                    "trade_calc_mode", "trade_mode",
                )
            }
        return NormalizedQuote(
            provider="Exness-MT5",
            feed_id=self.feed_id,
            instrument="XAUUSD",
            source_timestamp=source_timestamp,
            received_at=received_at,
            bid=self._field(tick, "bid"),
            ask=self._field(tick, "ask"),
            raw_payload=terminal_metadata,
        )

    def read_latest(self) -> NormalizedQuote:
        """Read the latest available terminal tick; polling may miss intermediate events."""
        self._ensure_symbol()
        tick = self.mt5.symbol_info_tick(self.symbol)
        if tick is None:
            raise RuntimeError(f"MT5 returned no latest tick for {self.symbol}")
        return self._normalize_tick(tick, self._received_at())

    def read_history(
        self,
        start: datetime,
        end: datetime,
        *,
        max_ticks: int = 100_000,
    ) -> tuple[NormalizedQuote, ...]:
        """Fetch a bounded historical interval using MT5's COPY_TICKS_ALL mode."""
        for value, name in ((start, "start"), (end, "end")):
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError(f"{name} must be timezone-aware")
        start_utc = start.astimezone(timezone.utc)
        end_utc = end.astimezone(timezone.utc)
        if end_utc <= start_utc:
            raise ValueError("end must be later than start")
        if not isinstance(max_ticks, int) or isinstance(max_ticks, bool) or max_ticks < 1:
            raise ValueError("max_ticks must be a positive integer")

        self._ensure_symbol()
        flags = getattr(self.mt5, "COPY_TICKS_ALL", None)
        if flags is None:
            raise RuntimeError("MT5 bridge does not expose COPY_TICKS_ALL")
        rows = self.mt5.copy_ticks_range(self.symbol, start_utc, end_utc, flags)
        if rows is None:
            error = getattr(self.mt5, "last_error", lambda: "unknown MT5 error")()
            raise RuntimeError(f"MT5 historical tick request failed: {error}")
        count = len(rows)
        if count > max_ticks:
            raise RuntimeError(
                f"MT5 returned {count} ticks, exceeding max_ticks={max_ticks}; request a smaller interval"
            )
        if count == 0:
            return ()

        received_at = self._received_at()
        normalized: list[NormalizedQuote] = []
        previous_timestamp: datetime | None = None
        for row in rows:
            quote = self._normalize_tick(row, received_at)
            if previous_timestamp is not None and quote.source_timestamp < previous_timestamp:
                raise RuntimeError("MT5 historical ticks are not in chronological order")
            previous_timestamp = quote.source_timestamp
            # The MT5 Python bridge may interpret datetime range boundaries at
            # second precision and include boundary-second spill rows. Preserve
            # chronological validation, but emit only observations in the exact
            # requested UTC interval.
            if start_utc <= quote.source_timestamp <= end_utc:
                normalized.append(quote)
        return tuple(normalized)
