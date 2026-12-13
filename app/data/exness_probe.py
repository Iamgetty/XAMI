"""One-shot, read-only Exness MT5 diagnostic for XAUUSDm.

Connects only to an already-running, authenticated terminal. It prints contract
metadata and a tiny quote/history summary to stdout; it never writes files,
reads account identifiers, or invokes trading methods.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from numbers import Integral
from typing import Any


SPEC_FIELDS = (
    "name", "trade_contract_size", "digits", "point", "trade_tick_size",
    "trade_tick_value", "volume_min", "volume_max", "volume_step",
    "currency_base", "currency_profit", "currency_margin",
    "trade_calc_mode", "trade_mode",
)


def _field(value: Any, name: str) -> Any:
    try:
        return value[name]
    except (TypeError, KeyError, IndexError, ValueError):
        return getattr(value, name, None)


def _iso_msc(value: Any) -> str | None:
    if not isinstance(value, Integral) or isinstance(value, bool) or value <= 0:
        return None
    return datetime.fromtimestamp(value // 1000, tz=timezone.utc).replace(
        microsecond=(value % 1000) * 1000
    ).isoformat()


def run_probe(mt5: Any, *, symbol: str = "XAUUSDm", history_seconds: int = 60,
              now: datetime | None = None) -> dict[str, Any]:
    """Inspect a running MT5 terminal without persisting or exposing account data."""
    if symbol != "XAUUSDm":
        raise ValueError("this XAMI probe is intentionally restricted to XAUUSDm")
    if not isinstance(history_seconds, int) or isinstance(history_seconds, bool) or not 1 <= history_seconds <= 300:
        raise ValueError("history_seconds must be an integer from 1 to 300")
    initialized = mt5.initialize()
    if not initialized:
        error = getattr(mt5, "last_error", lambda: "unknown MT5 error")()
        raise RuntimeError(f"MT5 initialize failed: {error}")
    try:
        terminal = mt5.terminal_info()
        if terminal is None or not bool(getattr(terminal, "connected", False)):
            raise RuntimeError("MT5 terminal is not connected to its broker server")
        info = mt5.symbol_info(symbol)
        if info is None or getattr(info, "name", None) != symbol:
            raise RuntimeError(f"MT5 does not expose the exact expected symbol {symbol}")
        if not mt5.symbol_select(symbol, True):
            raise RuntimeError(f"MT5 could not select {symbol} in Market Watch")
        tick = mt5.symbol_info_tick(symbol)
        if tick is None:
            raise RuntimeError(f"MT5 returned no latest tick for {symbol}")
        bid = Decimal(str(_field(tick, "bid")))
        ask = Decimal(str(_field(tick, "ask")))
        if not bid.is_finite() or not ask.is_finite() or bid <= 0 or ask < bid:
            raise RuntimeError("MT5 latest quote has invalid bid/ask values")
        source_msc = _field(tick, "time_msc")
        source_time = _iso_msc(source_msc)
        if source_time is None:
            raise RuntimeError("MT5 latest tick has no valid time_msc timestamp")
        received_at = (now or datetime.now(timezone.utc))
        if received_at.tzinfo is None or received_at.utcoffset() is None:
            raise ValueError("now must be timezone-aware")
        received_at = received_at.astimezone(timezone.utc)

        # MT5 history timestamps use the broker's quote clock. The local PC
        # clock can be skewed from that clock, so anchor the history request
        # and validation to the latest tick's source timestamp, not received_at.
        history_end = datetime.fromtimestamp(
            int(source_msc) // 1000, tz=timezone.utc
        ).replace(microsecond=(int(source_msc) % 1000) * 1000)
        start = history_end - timedelta(seconds=history_seconds)
        flags = getattr(mt5, "COPY_TICKS_ALL", None)
        if flags is None:
            raise RuntimeError("MT5 bridge does not expose COPY_TICKS_ALL")
        rows = mt5.copy_ticks_range(symbol, start, history_end, flags)
        if rows is None:
            error = getattr(mt5, "last_error", lambda: "unknown MT5 error")()
            raise RuntimeError(f"MT5 history probe failed: {error}")
        if len(rows) > 100_000:
            raise RuntimeError("MT5 returned more than 100000 history rows; reduce --history-seconds")
        # The MT5 Python bridge accepts datetime bounds at second precision.
        # It can therefore return boundary-second ticks just outside our exact
        # millisecond window. Validate timestamps, then retain only rows inside
        # the precise broker-tick interval instead of treating boundary spill
        # as a feed failure.
        start_msc = int(start.timestamp()) * 1000 + start.microsecond // 1000
        end_msc = int(source_msc)
        in_window = []
        previous_msc = None
        for row in rows:
            row_msc = _field(row, "time_msc")
            if not isinstance(row_msc, Integral) or isinstance(row_msc, bool) or row_msc <= 0:
                raise RuntimeError("MT5 history row has an invalid time_msc timestamp")
            if previous_msc is not None and row_msc < previous_msc:
                raise RuntimeError("MT5 history rows are not in chronological order")
            previous_msc = row_msc
            if start_msc <= row_msc <= end_msc:
                in_window.append(row)
        rows = in_window
        first_msc = _field(rows[0], "time_msc") if len(rows) else None
        last_msc = _field(rows[-1], "time_msc") if len(rows) else None
        return {
            "status": "read_only_probe",
            "broker": "MT5 terminal (broker identity not independently verified by this probe)",
            "broker_symbol": symbol,
            "canonical_instrument": "XAUUSD",
            "connected": True,
            "contract_specification": {
                name: str(getattr(info, name)) for name in SPEC_FIELDS
            },
            "latest_quote": {
                "bid": str(bid), "ask": str(ask),
                "source_time_msc": int(source_msc),
                "source_timestamp_utc": source_time,
                "observed_at_utc": received_at.isoformat(),
            },
            "history_probe": {
                "requested_start_utc": start.isoformat(),
                "requested_end_utc": history_end.isoformat(),
                "returned_tick_count": len(rows),
                "first_source_timestamp_utc": _iso_msc(first_msc),
                "last_source_timestamp_utc": _iso_msc(last_msc),
                "query_completion_is_not_event_receive_time": True,
            },
            "persistence": "none; output is stdout only",
            "trading": "no order or account mutation methods called",
            "limitations": [
                "Terminal metadata must be checked against the applicable Exness contract specification.",
                "This short probe does not establish complete history, lossless capture, or millisecond event cadence.",
                "No data-use or retention rights are inferred from terminal access.",
            ],
        }
    finally:
        mt5.shutdown()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbol", default="XAUUSDm")
    parser.add_argument("--history-seconds", type=int, default=60)
    args = parser.parse_args()
    try:
        import MetaTrader5 as mt5
    except ImportError as exc:
        raise SystemExit(
            "Install the official MetaTrader5 Python package in the same Windows "
            "Python environment as MT5, then rerun this command."
        ) from exc
    result = run_probe(mt5, symbol=args.symbol, history_seconds=args.history_seconds)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
