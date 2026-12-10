"""Read-only quote access through a locally running MetaTrader 5 terminal."""
from __future__ import annotations

from datetime import datetime, timezone
from numbers import Integral
from typing import Any, Callable, Iterable

from app.data.quote_contract import NormalizedQuote


class MT5ReadOnlyQuoteSource:
    """Read XAUUSD quotes from an already-running MT5 terminal.

    This adapter never submits, modifies or cancels orders. Historical retrieval
    is bounded by a caller-supplied UTC interval and a maximum returned-row count.
    """

    def __init__(
        self,
        mt5: Any,
        *,
        symbol: str = "XAUUSD",
        feed_id: str = "exness-mt5",
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if symbol != "XAUUSD":
            raise ValueError("broker symbol must be exactly XAUUSD; suffixed symbols need verification")
        if not isinstance(feed_id, str) or not feed_id.strip():
            raise ValueError("feed_id is required")
        self.mt5 = mt5
        self.symbol = symbol
        self.feed_id = feed_id
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def _ensure_symbol(self) -> None:
        info = self.mt5.symbol_info(self.symbol)
        if info is None:
            raise RuntimeError(f"MT5 does not expose symbol metadata for {self.symbol}")
        actual_name = getattr(info, "name", None)
        if actual_name != "XAUUSD":
            raise RuntimeError(f"MT5 symbol identity mismatch: expected XAUUSD, received {actual_name!r}")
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
        # not original network-wire bytes. Keep them as provenance metadata;
        # do not reinterpret broker tick volume as global market volume.
        terminal_metadata = {
            "time_msc": timestamp_ms,
            "flags": self._field(tick, "flags"),
            "last": self._field(tick, "last"),
            "volume": self._field(tick, "volume"),
            "volume_real": self._field(tick, "volume_real"),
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
        """Fetch a bounded historical interval using MT5's COPY_TICKS_ALL mode.

        Equal source timestamps are retained: they may represent distinct events.
        Rows must be chronological; this method never sorts or silently repairs
        provider output. received_at marks completion of the terminal query, not
        the original live-arrival time of each historical event.
        """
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
            normalized.append(quote)
            previous_timestamp = quote.source_timestamp
        return tuple(normalized)
