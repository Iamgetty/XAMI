""""Bounded, read-only TickFeed historical ingestion and archive qualification.

This command performs real historical REST requests, validates the supplier grant,
archives exact provider payloads, and commits the restart checkpoint only after
the atomic archive succeeds. It never places orders or touches an MT5 account.
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.data.approved_source_registry import (
    ApprovedSourceGrant,
    ApprovedSourceIngestionService,
    SQLiteApprovedSourceRegistry,
)
from app.data.cross_market_event_store import CrossMarketEventStore
from app.data.tickfeed_adapter import TickFeedRESTAdapter
from app.data.tickfeed_archive_pipeline import TickFeedArchivePipeline
from app.data.tickfeed_checkpoint import TickFeedCheckpointStore
from app.data.tickfeed_collector import TickFeedIncrementalCollector


EVIDENCE_REF = "xami-user-confirmed-tickfeed-supplier-approval"
UTC = timezone.utc
COVERAGE_CANDIDATE_MIN_EVENTS = 1_000


def _parse_time(value: str, name: str) -> datetime:
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{name} must be ISO-8601 with timezone, e.g. 2026-12-12T10:00:00Z") from exc
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError(f"{name} must include a timezone")
    return result.astimezone(UTC)


def run_qualification(
    *,
    start_time: datetime,
    end_time: datetime,
    database: str | Path,
    page_limit: int = 1000,
    max_requests: int = 5,
) -> dict:
    if start_time.tzinfo is None or start_time.utcoffset() is None:
        raise ValueError("start_time must be timezone-aware")
    if end_time.tzinfo is None or end_time.utcoffset() is None:
        raise ValueError("end_time must be timezone-aware")
    start_time = start_time.astimezone(UTC)
    end_time = end_time.astimezone(UTC)
    if end_time <= start_time:
        raise ValueError("end_time must be later than start_time")
    if end_time - start_time > timedelta(hours=24):
        raise ValueError("one qualification run is limited to a 24-hour source window")
    if isinstance(page_limit, bool) or not isinstance(page_limit, int) or not 1 <= page_limit <= 1000:
        raise ValueError("page_limit must be between 1 and 1000")
    if isinstance(max_requests, bool) or not isinstance(max_requests, int) or not 1 <= max_requests <= 5:
        raise ValueError("max_requests must be between 1 and 5")

    api_key = os.environ.get("TICKFEED_API_KEY", "")
    if not api_key.strip():
        raise ValueError("Set TICKFEED_API_KEY in the process environment; never pass it as a command-line argument")

    db_path = Path(database)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    now = datetime.now(UTC)
    registry = SQLiteApprovedSourceRegistry(db_path)
    # Supplier approval and indefinite retention were explicitly confirmed by
    # the user. This grant remains limited to archive/replay/research purposes.
    try:
        registry.authorize(
            provider="TickFeed", feed_id="tickfeed-rest-ticks",
            instrument="XAUUSD", market_type="spot_otc", purpose="archive", at=now,
        )
    except PermissionError as exc:
        if "no supplier grant" not in str(exc):
            raise
        registry.register(ApprovedSourceGrant(
            provider="TickFeed",
            feed_id="tickfeed-rest-ticks",
            market_type="spot_otc",
            instruments=frozenset({"XAUUSD"}),
            permitted_purposes=frozenset({"archive", "replay", "research"}),
            rights_status="research_approved",
            evidence_ref=EVIDENCE_REF,
            approved_at=now - timedelta(minutes=1),
            expires_at=datetime.max.replace(tzinfo=UTC),
            retention_days=None,
        ))

    adapter = TickFeedRESTAdapter(
        api_key=api_key,
        rights_evidence_ref=EVIDENCE_REF,
        rights_status="research_approved",
    )
    store = CrossMarketEventStore(db_path)
    checkpoint = TickFeedCheckpointStore(db_path)
    collector = TickFeedIncrementalCollector(
        adapter,
        start_time=start_time,
        overlap=timedelta(seconds=3),
        page_limit=page_limit,
        max_requests_per_minute=max_requests,
        checkpoint_store=checkpoint,
    )
    pipeline = TickFeedArchivePipeline(
        collector,
        ApprovedSourceIngestionService(registry, store),
    )
    result = pipeline.collect_and_archive_once(end_time=end_time)
    archived = list(store.iter_events_after_id("TickFeed", "tickfeed-rest-ticks"))

    source_times = [event.observation.source_timestamp for event in result.poll.events]
    unique_source_times = sorted(set(source_times))
    source_span_seconds = (
        (unique_source_times[-1] - unique_source_times[0]).total_seconds()
        if len(unique_source_times) >= 2 else 0.0
    )
    event_count = len(result.archived_event_ids)
    coverage_status = (
        "no_events"
        if event_count == 0
        else "insufficient_sample"
        if event_count < COVERAGE_CANDIDATE_MIN_EVENTS
        else "coverage_candidate_requires_gap_and_session_review"
    )

    return {
        # "qualified" is retained for compatibility and means the endpoint,
        # rights gate, archive transaction and checkpoint path completed.
        # It does NOT mean historical coverage is sufficient for research.
        "status": "qualified" if event_count else "no_events_in_requested_window",
        "pipeline_status": "connected_and_archived" if event_count else "no_events",
        "qualification_scope": "endpoint_and_archive_pipeline_smoke_test_only",
        "historical_coverage_status": coverage_status,
        "coverage_candidate_min_events": COVERAGE_CANDIDATE_MIN_EVENTS,
        "provider": "TickFeed",
        "instrument": "XAUUSD",
        "feed": "tickfeed-rest-ticks",
        "window_start_utc": result.poll.window_start.isoformat(),
        "window_end_utc": result.poll.window_end.isoformat(),
        "next_cursor_utc": result.poll.next_cursor.isoformat(),
        "requests_used": result.poll.request_count,
        "requests_budget": max_requests,
        "fetched_events": result.poll.fetched_count,
        "overlap_duplicates_suppressed": result.poll.duplicate_overlap_count,
        "archived_events_this_run": event_count,
        "archived_events_total": len(archived),
        "unique_source_timestamps_this_run": len(unique_source_times),
        "first_source_timestamp_utc": unique_source_times[0].isoformat() if unique_source_times else None,
        "last_source_timestamp_utc": unique_source_times[-1].isoformat() if unique_source_times else None,
        "source_timestamp_span_seconds": source_span_seconds,
        "archive_database": str(db_path),
        "checkpoint_committed_after_archive": True,
        "retention": "indefinite, per user-confirmed supplier approval",
        "rights_scope": ["archive", "replay", "research"],
        "execution": "none; read-only market-data ingestion",
        "note": (
            "Pipeline qualification is not historical-data qualification. "
            "Coverage remains insufficient until a substantial sample passes "
            "timestamp, gap, duplicate, session and replay checks."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start-time", required=True, help="ISO-8601 source timestamp, e.g. 2026-12-12T10:00:00Z")
    parser.add_argument("--end-time", help="ISO-8601 source timestamp; defaults to current UTC time")
    parser.add_argument("--database", default="data/stage1/tickfeed.sqlite")
    parser.add_argument("--page-limit", type=int, default=1000)
    parser.add_argument("--max-requests", type=int, default=5)
    args = parser.parse_args()
    try:
        start = _parse_time(args.start_time, "start-time")
        end = _parse_time(args.end_time, "end-time") if args.end_time else datetime.now(UTC)
        result = run_qualification(
            start_time=start, end_time=end, database=args.database,
            page_limit=args.page_limit, max_requests=args.max_requests,
        )
    except (ValueError, RuntimeError, PermissionError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, indent=2))
        return 1
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "qualified" else 2


if __name__ == "__main__":
    raise SystemExit(main())
