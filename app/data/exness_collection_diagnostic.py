"""Bounded, stdout-only Exness MT5 history-polling diagnostic for XAUUSDm.

Measures what repeated COPY_TICKS_ALL history queries return with an overlap.
It is not a lossless capture or feed-latency guarantee and never trades.
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import time
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from numbers import Integral
from typing import Any, Callable

from app.data.exness_probe import _field, _iso_msc

MAX_SAMPLES = 120
MIN_INTERVAL_MS = 100
MAX_INTERVAL_MS = 5_000
MAX_OVERLAP_SECONDS = 30
MAX_TICKS_PER_QUERY = 100_000


def _epoch_msc_datetime(value: int) -> datetime:
    return datetime.fromtimestamp(value // 1000, tz=timezone.utc).replace(
        microsecond=(value % 1000) * 1000
    )


def _valid_quote(row: Any) -> tuple[Decimal, Decimal]:
    try:
        bid = Decimal(str(_field(row, "bid")))
        ask = Decimal(str(_field(row, "ask")))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise RuntimeError("MT5 history row has invalid bid/ask values") from exc
    if not bid.is_finite() or not ask.is_finite() or bid <= 0 or ask < bid:
        raise RuntimeError("MT5 history row has invalid bid/ask values")
    return bid, ask


_CONTRACT_SPEC_FIELDS = (
    "digits", "point", "trade_contract_size", "trade_tick_size",
    "trade_tick_value", "trade_tick_value_profit", "trade_tick_value_loss",
    "volume_min", "volume_max", "volume_step", "trade_mode",
    "currency_base", "currency_profit", "currency_margin",
    "trade_stops_level", "trade_freeze_level",
)


def _contract_specification(info: Any) -> dict[str, Any]:
    """Return an allowlisted, JSON-safe snapshot of broker symbol metadata."""
    values: dict[str, Any] = {}
    missing: list[str] = []
    for field in _CONTRACT_SPEC_FIELDS:
        value = getattr(info, field, None)
        if value is None:
            missing.append(field)
            continue
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            missing.append(field)
            continue
        if isinstance(value, float) and not math.isfinite(value):
            missing.append(field)
            continue
        values[field] = value
    return {
        "fields": values,
        "missing_fields": missing,
        "complete": not missing,
        "note": "Broker-reported symbol metadata; verify against current Exness contract specifications before risk sizing.",
    }


def run_collection_diagnostic(
    mt5: Any,
    *,
    symbol: str = "XAUUSDm",
    samples: int = 20,
    interval_ms: int = 1_000,
    overlap_seconds: int = 5,
    monotonic_ns: Callable[[], int] | None = None,
    sleep: Callable[[float], None] | None = None,
) -> dict[str, Any]:
    """Run bounded overlapping history polls without persisting any observations."""
    if symbol != "XAUUSDm":
        raise ValueError("this XAMI diagnostic is intentionally restricted to XAUUSDm")
    if not isinstance(samples, int) or isinstance(samples, bool) or not 2 <= samples <= MAX_SAMPLES:
        raise ValueError(f"samples must be an integer from 2 to {MAX_SAMPLES}")
    if not isinstance(interval_ms, int) or isinstance(interval_ms, bool) or not MIN_INTERVAL_MS <= interval_ms <= MAX_INTERVAL_MS:
        raise ValueError(f"interval_ms must be an integer from {MIN_INTERVAL_MS} to {MAX_INTERVAL_MS}")
    if not isinstance(overlap_seconds, int) or isinstance(overlap_seconds, bool) or not 1 <= overlap_seconds <= MAX_OVERLAP_SECONDS:
        raise ValueError(f"overlap_seconds must be an integer from 1 to {MAX_OVERLAP_SECONDS}")

    mono = monotonic_ns or time.monotonic_ns
    pause = sleep or time.sleep
    if not mt5.initialize():
        error = getattr(mt5, "last_error", lambda: "unknown MT5 error")()
        raise RuntimeError(f"MT5 initialize failed: {error}")
    try:
        terminal = mt5.terminal_info()
        if terminal is None or not bool(getattr(terminal, "connected", False)):
            raise RuntimeError("MT5 terminal is not connected to its broker server")
        info = mt5.symbol_info(symbol)
        if info is None or getattr(info, "name", None) != symbol:
            raise RuntimeError(f"MT5 does not expose the exact expected symbol {symbol}")
        contract_specification = _contract_specification(info)
        if not mt5.symbol_select(symbol, True):
            raise RuntimeError(f"MT5 could not select {symbol} in Market Watch")
        if getattr(mt5, "COPY_TICKS_ALL", None) is None:
            raise RuntimeError("MT5 bridge does not expose COPY_TICKS_ALL")

        first_tick = mt5.symbol_info_tick(symbol)
        first_msc = _field(first_tick, "time_msc") if first_tick is not None else None
        if not isinstance(first_msc, Integral) or isinstance(first_msc, bool) or first_msc <= 0:
            raise RuntimeError("MT5 latest tick has no valid time_msc timestamp")
        first_msc = int(first_msc)
        previous_latest_msc = first_msc
        prior_poll_latest_msc: int | None = None
        emitted_counts: Counter[tuple[int, Decimal, Decimal]] = Counter()
        observed_timestamps: set[int] = set()
        query_durations_ms: list[float] = []
        fetched_count = emitted_count = overlap_suppressed = late_arrivals = 0
        empty_polls = 0
        out_of_window_rows = 0
        poll_records: list[dict[str, Any]] = []
        max_gap_ms = 0

        for index in range(samples):
            latest = mt5.symbol_info_tick(symbol)
            latest_msc = _field(latest, "time_msc") if latest is not None else None
            if not isinstance(latest_msc, Integral) or isinstance(latest_msc, bool) or latest_msc <= 0:
                raise RuntimeError("MT5 latest tick has no valid time_msc timestamp")
            latest_msc = int(latest_msc)
            if latest_msc < previous_latest_msc:
                raise RuntimeError("MT5 latest source timestamp moved backwards")

            # Include the configured lookback on the very first poll too. Clamping
            # to first_msc collapses a closed-market query to a 1 ms boundary and
            # prevents us from qualifying any already-recorded terminal history.
            query_start_msc = max(1, previous_latest_msc - overlap_seconds * 1000)
            query_start = _epoch_msc_datetime(query_start_msc)
            # MT5's range API can return an effectively unbounded boundary batch
            # when date_from == date_to (common while the market is closed and
            # the terminal's latest tick has not advanced). Use a 1 ms exclusive
            # upper boundary, while still filtering returned rows to latest_msc.
            query_end = _epoch_msc_datetime(latest_msc + 1)
            started = mono()
            rows = mt5.copy_ticks_range(symbol, query_start, query_end, mt5.COPY_TICKS_ALL)
            duration_ns = mono() - started
            if duration_ns < 0:
                raise RuntimeError("monotonic clock moved backwards")
            if rows is None:
                error = getattr(mt5, "last_error", lambda: "unknown MT5 error")()
                raise RuntimeError(f"MT5 history query failed: {error}")
            if len(rows) >= MAX_TICKS_PER_QUERY:
                raise RuntimeError("MT5 history query reached the 100000-row safety ceiling; reduce the interval")
            query_durations_ms.append(duration_ns / 1_000_000)

            prior_counts = {
                key: count for key, count in emitted_counts.items()
                if key[0] >= query_start_msc
            }
            batch_counts: Counter[tuple[int, Decimal, Decimal]] = Counter()
            new_this_poll = late_this_poll = out_of_window_this_poll = 0
            previous_row_msc = None
            for row in rows:
                row_msc = _field(row, "time_msc")
                if not isinstance(row_msc, Integral) or isinstance(row_msc, bool) or row_msc <= 0:
                    raise RuntimeError("MT5 history row has an invalid time_msc timestamp")
                row_msc = int(row_msc)
                if previous_row_msc is not None and row_msc < previous_row_msc:
                    raise RuntimeError("MT5 history rows are not in chronological order")
                previous_row_msc = row_msc
                if row_msc < query_start_msc or row_msc > latest_msc:
                    out_of_window_this_poll += 1
                    continue
                bid, ask = _valid_quote(row)
                key = (row_msc, bid, ask)
                batch_counts[key] += 1
                if batch_counts[key] > prior_counts.get(key, 0):
                    new_this_poll += 1
                    if prior_poll_latest_msc is not None and row_msc <= prior_poll_latest_msc:
                        late_this_poll += 1
                    observed_timestamps.add(row_msc)

            for key, count in batch_counts.items():
                emitted_counts[key] = max(emitted_counts.get(key, 0), count)
            # Keep deduplication state bounded to the active overlap horizon.
            emitted_counts = Counter({
                key: count for key, count in emitted_counts.items()
                if key[0] >= query_start_msc
            })
            if len(rows) == 0:
                empty_polls += 1
            fetched_count += len(rows)
            emitted_count += new_this_poll
            overlap_suppressed += len(rows) - new_this_poll - out_of_window_this_poll
            out_of_window_rows += out_of_window_this_poll
            late_arrivals += late_this_poll
            ordered_times = sorted(observed_timestamps)
            if len(ordered_times) > 1:
                max_gap_ms = max(
                    max_gap_ms,
                    max(b - a for a, b in zip(ordered_times, ordered_times[1:])),
                )
            poll_records.append({
                "poll": index + 1,
                "latest_source_timestamp_utc": _iso_msc(latest_msc),
                "query_start_utc": query_start.isoformat(),
                "query_end_utc": query_end.isoformat(),
                "query_duration_ms": round(query_durations_ms[-1], 3),
                "fetched_rows": len(rows),
                "newly_observed_rows": new_this_poll,
                "overlap_suppressed_rows": len(rows) - new_this_poll - out_of_window_this_poll,
                "out_of_window_rows": out_of_window_this_poll,
                "late_arrivals_within_overlap": late_this_poll,
            })
            previous_latest_msc = latest_msc
            prior_poll_latest_msc = latest_msc
            if index + 1 < samples:
                pause(interval_ms / 1000)

        distinct_timestamps = sorted(observed_timestamps)
        return {
            "status": "read_only_collection_diagnostic",
            "broker_symbol": symbol,
            "canonical_instrument": "XAUUSD",
            "contract_specification": contract_specification,
            "poll_count": samples,
            "configured_interval_ms": interval_ms,
            "overlap_seconds": overlap_seconds,
            "polls": poll_records,
            "summary": {
                "fetched_rows": fetched_count,
                "newly_observed_rows": emitted_count,
                "overlap_suppressed_rows": overlap_suppressed,
                "out_of_window_rows": out_of_window_rows,
                "late_arrivals_within_overlap": late_arrivals,
                "empty_polls": empty_polls,
                "distinct_source_timestamps": len(distinct_timestamps),
                "first_source_timestamp_utc": _iso_msc(distinct_timestamps[0]) if distinct_timestamps else None,
                "last_source_timestamp_utc": _iso_msc(distinct_timestamps[-1]) if distinct_timestamps else None,
                "largest_gap_between_observed_timestamps_ms": max_gap_ms,
                "query_duration_min_ms": round(min(query_durations_ms), 3),
                "query_duration_median_ms": round(statistics.median(query_durations_ms), 3),
                "query_duration_max_ms": round(max(query_durations_ms), 3),
            },
            "interpretation": [
                "Counts describe rows returned by these bounded terminal-history queries, not independently verified complete market capture.",
                "Overlap suppression uses timestamp/bid/ask multiplicity because MT5 does not expose a unique event sequence ID here.",
                "Late arrivals are only detectable when they appear inside the configured overlap horizon.",
                "The largest observed timestamp gap is diagnostic, not proof of missing ticks or market inactivity.",
                "Poll interval and millisecond source timestamps do not establish millisecond delivery cadence or one-way latency.",
                "This diagnostic does not write files, retain market observations, or invoke account mutation or trading methods.",
            ],
            "persistence": "none; output is stdout only",
            "trading": "no order or account mutation methods called",
        }
    finally:
        mt5.shutdown()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbol", default="XAUUSDm")
    parser.add_argument("--samples", type=int, default=20)
    parser.add_argument("--interval-ms", type=int, default=1_000)
    parser.add_argument("--overlap-seconds", type=int, default=5)
    args = parser.parse_args()
    try:
        import MetaTrader5 as mt5
    except ImportError as exc:
        raise SystemExit(
            "Install the official MetaTrader5 Python package in the same Windows "
            "Python environment as MT5, then rerun this command."
        ) from exc
    result = run_collection_diagnostic(
        mt5, symbol=args.symbol, samples=args.samples,
        interval_ms=args.interval_ms, overlap_seconds=args.overlap_seconds,
    )
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
