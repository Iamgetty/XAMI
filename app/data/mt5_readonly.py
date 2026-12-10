"""Read-only quote access through a locally running MetaTrader 5 terminal."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable

from app.data.quote_contract import NormalizedQuote


class MT5ReadOnlyQuoteSource:
    """Read one latest XAUUSD quote; never submits, modifies or cancels orders."""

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

    def read_latest(self) -> NormalizedQuote:
        info = self.mt5.symbol_info(self.symbol)
        if info is None:
            raise RuntimeError(f"MT5 does not expose symbol metadata for {self.symbol}")
        actual_name = getattr(info, "name", None)
        if actual_name != "XAUUSD":
            raise RuntimeError(f"MT5 symbol identity mismatch: expected XAUUSD, received {actual_name!r}")
        if not self.mt5.symbol_select(self.symbol, True):
            raise RuntimeError(f"MT5 could not select {self.symbol} in Market Watch")
        tick = self.mt5.symbol_info_tick(self.symbol)
        if tick is None:
            raise RuntimeError(f"MT5 returned no latest tick for {self.symbol}")
        timestamp_ms = getattr(tick, "time_msc", None)
        if not isinstance(timestamp_ms, int) or isinstance(timestamp_ms, bool) or timestamp_ms <= 0:
            raise RuntimeError("MT5 tick is missing a valid millisecond source timestamp")
        received_at = self.clock()
        if received_at.tzinfo is None or received_at.utcoffset() is None:
            raise ValueError("clock must return a timezone-aware datetime")
        source_timestamp = datetime.fromtimestamp(timestamp_ms / 1000, tz=timezone.utc)
        return NormalizedQuote(
            provider="Exness-MT5",
            feed_id=self.feed_id,
            instrument="XAUUSD",
            source_timestamp=source_timestamp,
            received_at=received_at.astimezone(timezone.utc),
            bid=getattr(tick, "bid", None),
            ask=getattr(tick, "ask", None),
        )
