"""Bounded read-only MT5 source-clock diagnostic for XAUUSDm.

Brackets each latest-tick request with local UTC wall-clock and monotonic
timestamps. Offset is an estimate with call-duration uncertainty, not latency.
"""
from __future__ import annotations

import argparse
import json
import statistics
import time
from datetime import datetime, timezone
from numbers import Integral
from typing import Any, Callable

from app.data.exness_probe import _field, _iso_msc

MAX_SAMPLES = 120
MIN_INTERVAL_MS = 10
MAX_INTERVAL_MS = 5_000


def run_clock_diagnostic(
    mt5: Any,
    *,
    symbol: str = "XAUUSDm",
    samples: int = 20,
    interval_ms: int = 250,
    wall_clock: Callable[[], datetime] | None = None,
    monotonic_ns: Callable[[], int] | None = None,
    sleep: Callable[[float], None] | None = None,
) -> dict[str, Any]:
    """Sample latest MT5 ticks without persistence or trading/account APIs."""
    if symbol != "XAUUSDm":
        raise ValueError("this XAMI diagnostic is intentionally restricted to XAUUSDm")
    if not isinstance(samples, int) or isinstance(samples, bool) or not 2 <= samples <= MAX_SAMPLES:
        raise ValueError(f"samples must be an integer from 2 to {MAX_SAMPLES}")
    if not isinstance(interval_ms, int) or isinstance(interval_ms, bool) or not MIN_INTERVAL_MS <= interval_ms <= MAX_INTERVAL_MS:
        raise ValueError(f"interval_ms must be an integer from {MIN_INTERVAL_MS} to {MAX_INTERVAL_MS}")

    wall = wall_clock or (lambda: datetime.now(timezone.utc))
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
        if not mt5.symbol_select(symbol, True):
            raise RuntimeError(f"MT5 could not select {symbol} in Market Watch")

        records: list[dict[str, Any]] = []
        first_seen_offsets: list[float] = []
        seen_source_timestamps: set[int] = set()
        repeated_source_timestamp_count = 0
        for index in range(samples):
            before_wall = wall()
            if before_wall.tzinfo is None or before_wall.utcoffset() is None:
                raise ValueError("wall_clock must return timezone-aware datetimes")
            before_wall = before_wall.astimezone(timezone.utc)
            before_mono = mono()
            tick = mt5.symbol_info_tick(symbol)
            after_mono = mono()
            after_wall = wall()
            if after_wall.tzinfo is None or after_wall.utcoffset() is None:
                raise ValueError("wall_clock must return timezone-aware datetimes")
            after_wall = after_wall.astimezone(timezone.utc)
            if tick is None:
                raise RuntimeError(f"MT5 returned no latest tick for {symbol}")
            source_msc = _field(tick, "time_msc")
            if not isinstance(source_msc, Integral) or isinstance(source_msc, bool) or source_msc <= 0:
                raise RuntimeError("MT5 latest tick has no valid time_msc timestamp")
            source_msc = int(source_msc)
            duration_ms = max(0, after_mono - before_mono) / 1_000_000
            midpoint_epoch_ms = (
                before_wall.timestamp() * 1000 + after_wall.timestamp() * 1000
            ) / 2
            offset_ms = source_msc - midpoint_epoch_ms
            is_new_source_timestamp = source_msc not in seen_source_timestamps
            if is_new_source_timestamp:
                seen_source_timestamps.add(source_msc)
                first_seen_offsets.append(offset_ms)
            else:
                repeated_source_timestamp_count += 1
            records.append({
                "sample": index + 1,
                "observation_kind": (
                    "new_source_timestamp" if is_new_source_timestamp
                    else "repeated_latest_tick"
                ),
                "source_time_msc": source_msc,
                "source_timestamp_utc": _iso_msc(source_msc),
                "local_before_utc": before_wall.isoformat(),
                "local_after_utc": after_wall.isoformat(),
                "request_duration_ms": round(duration_ms, 3),
                "source_minus_local_midpoint_ms": round(offset_ms, 3),
                "offset_uncertainty_at_least_ms": round(duration_ms / 2 + 0.5, 3),
            })
            if index + 1 < samples:
                pause(interval_ms / 1000)

        offsets = [row["source_minus_local_midpoint_ms"] for row in records]
        durations = [row["request_duration_ms"] for row in records]
        distinct = len(seen_source_timestamps)
        return {
            "status": "read_only_clock_diagnostic",
            "broker_symbol": symbol,
            "canonical_instrument": "XAUUSD",
            "sample_count": len(records),
            "configured_interval_ms": interval_ms,
            "samples": records,
            "summary": {
                "offset_definition": "source timestamp minus midpoint of local UTC request bracket",
                "all_sample_offset_min_ms": round(min(offsets), 3),
                "all_sample_offset_median_ms": round(statistics.median(offsets), 3),
                "all_sample_offset_max_ms": round(max(offsets), 3),
                "all_sample_offset_range_ms": round(max(offsets) - min(offsets), 3),
                # Backward-compatible aliases; these include repeated-tick age.
                "offset_min_ms": round(min(offsets), 3),
                "offset_median_ms": round(statistics.median(offsets), 3),
                "offset_max_ms": round(max(offsets), 3),
                "offset_range_ms": round(max(offsets) - min(offsets), 3),
                "first_to_last_observation_offset_change_ms": round(offsets[-1] - offsets[0], 3),
                "first_seen_tick_offset_min_ms": round(min(first_seen_offsets), 3),
                "first_seen_tick_offset_median_ms": round(statistics.median(first_seen_offsets), 3),
                "first_seen_tick_offset_max_ms": round(max(first_seen_offsets), 3),
                "first_seen_tick_offset_range_ms": round(
                    max(first_seen_offsets) - min(first_seen_offsets), 3
                ),
                "first_to_last_distinct_tick_offset_change_ms": round(
                    first_seen_offsets[-1] - first_seen_offsets[0], 3
                ),
                "request_duration_min_ms": round(min(durations), 3),
                "request_duration_mean_ms": round(statistics.mean(durations), 3),
                "request_duration_max_ms": round(max(durations), 3),
                "distinct_source_timestamps": distinct,
                "repeated_source_timestamp_count": repeated_source_timestamp_count,
            },
            "interpretation": [
                "Offset is a source-clock comparison, not one-way feed or network latency.",
                "The half-call-duration plus one-millisecond bound is a measurement bracket, not a calibrated server-clock uncertainty.",
                "Repeated latest-tick observations are separated from first-seen source timestamps; all-sample offset range includes tick age and must not be interpreted as clock drift.",
                "First-seen-tick offset changes are a short-window clock comparison, not calibrated clock synchronization or one-way latency.",
                "Repeated timestamps can mean no newer terminal tick was observed during sampling; they do not prove a feed stall.",
                "This latest-tick polling diagnostic can miss intermediate ticks and does not establish capture completeness or event cadence.",
                "Do not enable latency-based feed-health decisions from this output alone.",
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
    parser.add_argument("--interval-ms", type=int, default=250)
    args = parser.parse_args()
    try:
        import MetaTrader5 as mt5
    except ImportError as exc:
        raise SystemExit(
            "Install the official MetaTrader5 Python package in the same Windows "
            "Python environment as MT5, then rerun this command."
        ) from exc
    result = run_clock_diagnostic(
        mt5, symbol=args.symbol, samples=args.samples, interval_ms=args.interval_ms
    )
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
