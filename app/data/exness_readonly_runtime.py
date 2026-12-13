"""Bounded read-only Exness MT5 collection runtime with durable restart recovery.

Requires an operator-supplied contract specification independently verified
against the applicable Exness specification. The process never trades.
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from app.data.mt5_checkpoint import MT5CheckpointStore
from app.data.mt5_polling import MT5IncrementalTickCollector
from app.data.mt5_readonly import MT5InstrumentSpecification, MT5ReadOnlyQuoteSource
from app.data.mt5_runtime import MT5PollingRuntime
from app.intelligence.mt5_polling_bridge import MT5PollingIntelligenceBridge

MAX_RUNTIME_SECONDS = 3600
SPECIFICATION_FIELDS = {
    "trade_contract_size", "digits", "point", "trade_tick_size",
    "trade_tick_value", "volume_min", "volume_max", "volume_step",
    "currency_base", "currency_profit", "currency_margin",
    "trade_calc_mode", "trade_mode",
}


def load_verified_specification(path: str | Path) -> MT5InstrumentSpecification:
    """Load exact terminal values from an operator-reviewed JSON document."""
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("verified specification file could not be read as JSON") from exc
    if not isinstance(raw, dict) or set(raw) != SPECIFICATION_FIELDS:
        raise ValueError("specification JSON must contain exactly the required MT5 contract fields")
    return MT5InstrumentSpecification(**raw)


def run_readonly_runtime(
    mt5: Any,
    *,
    specification: MT5InstrumentSpecification,
    database: str | Path = "data/stage1/exness-mt5.sqlite",
    duration_seconds: int = 300,
    poll_interval_seconds: float = 0.25,
    initial_history_seconds: int = 60,
) -> dict[str, Any]:
    """Run bounded MT5 polling, paper decisions and SQLite checkpoint commits."""
    if not isinstance(duration_seconds, int) or isinstance(duration_seconds, bool) or not 1 <= duration_seconds <= MAX_RUNTIME_SECONDS:
        raise ValueError(f"duration_seconds must be from 1 to {MAX_RUNTIME_SECONDS}")
    if not isinstance(initial_history_seconds, int) or isinstance(initial_history_seconds, bool) or not 1 <= initial_history_seconds <= 3600:
        raise ValueError("initial_history_seconds must be from 1 to 3600")
    if isinstance(poll_interval_seconds, bool) or not isinstance(poll_interval_seconds, (int, float)) or not 0.1 <= poll_interval_seconds <= 5:
        raise ValueError("poll_interval_seconds must be between 0.1 and 5 seconds")

    if not mt5.initialize():
        error = getattr(mt5, "last_error", lambda: "unknown MT5 error")()
        raise RuntimeError(f"MT5 initialize failed: {error}")
    try:
        terminal = mt5.terminal_info()
        if terminal is None or not bool(getattr(terminal, "connected", False)):
            raise RuntimeError("MT5 terminal is not connected to its broker server")
        info = mt5.symbol_info("XAUUSDm")
        if info is None or getattr(info, "name", None) != "XAUUSDm":
            raise RuntimeError("MT5 does not expose the exact expected symbol XAUUSDm")
        actual = MT5InstrumentSpecification.from_terminal_info(info)
        if actual != specification:
            raise RuntimeError("Live XAUUSDm contract metadata does not match the operator-verified specification")
        source = MT5ReadOnlyQuoteSource(
            mt5, symbol="XAUUSDm", feed_id="exness-mt5",
            verified_specification=specification,
        )
        initial_quote = source.read_latest()
        # Anchor collection to the broker tick clock, not the PC wall clock;
        # local clock skew must not move the MT5 history cursor beyond market time.
        start = initial_quote.source_timestamp - timedelta(seconds=initial_history_seconds)
        collector = MT5IncrementalTickCollector(source, start=start)
        bridge = MT5PollingIntelligenceBridge(collector)
        store = MT5CheckpointStore(database)
        runtime = MT5PollingRuntime(
            bridge, store, poll_interval_seconds=float(poll_interval_seconds),
            clock=lambda: source.read_latest().source_timestamp,
        )
        restored = runtime.restore()
        started_at = datetime.now(timezone.utc)
        runtime.start()
        deadline = time.monotonic() + duration_seconds
        interrupted = False
        try:
            while time.monotonic() < deadline:
                time.sleep(min(0.25, max(0.0, deadline - time.monotonic())))
        except KeyboardInterrupt:
            interrupted = True
        finally:
            stopped = runtime.stop(timeout=10)
        snapshot = runtime.snapshot()
        return {
            "status": "completed" if stopped and snapshot.successful_polls > 0 else "incomplete",
            "mode": "read_only_collection_and_paper_decisions",
            "broker_symbol": "XAUUSDm",
            "canonical_instrument": "XAUUSD",
            "started_at_utc": started_at.isoformat(),
            "finished_at_utc": datetime.now(timezone.utc).isoformat(),
            "duration_limit_seconds": duration_seconds,
            "interrupted": interrupted,
            "checkpoint_restored_at_start": restored,
            "database": str(database),
            "runtime_stopped": stopped,
            "successful_polls": snapshot.successful_polls,
            "failed_polls": snapshot.failed_polls,
            "decisions_emitted": snapshot.decisions_emitted,
            "last_source_timestamp_utc": (
                snapshot.last_source_timestamp.isoformat()
                if snapshot.last_source_timestamp else None
            ),
            "last_error_type": snapshot.last_error_type,
            "last_error": snapshot.last_error,
            "runtime_state": snapshot.state.value,
            "trading": "disabled; no order/account mutation methods called",
            "limitations": [
                "MT5 COPY_TICKS_ALL history polling is not a lossless streaming feed.",
                "Checkpoint recovery resumes the collector and paper-decision state, not broker orders.",
                "A successful process run does not by itself prove complete market capture or execution readiness.",
            ],
        }
    finally:
        mt5.shutdown()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verified-specification", required=True,
                        help="JSON file containing independently verified XAUUSDm contract metadata")
    parser.add_argument("--confirm-specification-verified", action="store_true",
                        help="Required acknowledgement that the JSON values were checked against Exness specifications")
    parser.add_argument("--database", default="data/stage1/exness-mt5.sqlite")
    parser.add_argument("--duration-seconds", type=int, default=300)
    parser.add_argument("--poll-interval-seconds", type=float, default=0.25)
    parser.add_argument("--initial-history-seconds", type=int, default=60)
    args = parser.parse_args()
    if not args.confirm_specification_verified:
        parser.error("review the specification against Exness, then pass --confirm-specification-verified")
    try:
        import MetaTrader5 as mt5
    except ImportError as exc:
        raise SystemExit("Install the official MetaTrader5 Python package in the MT5 Windows Python environment.") from exc
    specification = load_verified_specification(args.verified_specification)
    result = run_readonly_runtime(
        mt5, specification=specification, database=args.database,
        duration_seconds=args.duration_seconds,
        poll_interval_seconds=args.poll_interval_seconds,
        initial_history_seconds=args.initial_history_seconds,
    )
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "completed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
