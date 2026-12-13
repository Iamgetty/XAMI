"""Streaming historical replay through the integrated XAUUSD intelligence engine.

Reads validated bid/ask CSV rows incrementally. It does not execute orders,
download data, or infer missing observations.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from app.data.provenance import DatasetManifest
from typing import Iterable

from app.data.csv_ingest import iter_xauusd_csv
from app.intelligence.decision_engine import DecisionConfig, IntegratedDecisionEngine
from app.models import Tick


@dataclass(frozen=True)
class ReplaySummary:
    source: str | None
    rows_seen: int
    ticks_processed: int
    rows_rejected: int
    first_timestamp: datetime | None
    last_timestamp: datetime | None
    actions: dict[str, int]
    reasons: dict[str, int]
    final_decision: dict | None
    paper_only: bool = True


def replay_ticks(
    ticks: Iterable[Tick],
    *,
    config: DecisionConfig | None = None,
) -> ReplaySummary:
    """Replay one chronological provider feed; fail on mixed or unordered data."""
    engine = IntegratedDecisionEngine(config)
    actions: Counter[str] = Counter()
    reasons: Counter[str] = Counter()
    first_timestamp = last_timestamp = None
    source = None
    processed = 0
    final_decision = None

    for tick in ticks:
        if source is None:
            source = tick.source
        elif tick.source != source:
            raise ValueError("a replay must contain exactly one provider/feed")
        decision = engine.update(tick)
        first_timestamp = first_timestamp or tick.timestamp
        last_timestamp = tick.timestamp
        actions[decision.action] += 1
        reasons[decision.reason] += 1
        final_decision = asdict(decision)
        processed += 1

    return ReplaySummary(
        source=source,
        rows_seen=processed,
        ticks_processed=processed,
        rows_rejected=0,
        first_timestamp=first_timestamp,
        last_timestamp=last_timestamp,
        actions=dict(sorted(actions.items())),
        reasons=dict(sorted(reasons.items())),
        final_decision=final_decision,
    )


def replay_csv(
    path: str | Path,
    *,
    manifest_path: str | Path,
    config: DecisionConfig | None = None,
) -> ReplaySummary:
    """Replay only a hash-verified dataset whose manifest approves research use."""
    manifest_file = Path(manifest_path).resolve()
    manifest = DatasetManifest.load(manifest_file)
    manifest.require_research_approval()
    manifest.verify_file(root=manifest_file.parent)
    dataset_file = (manifest_file.parent / manifest.source_file).resolve()
    if Path(path).resolve() != dataset_file:
        raise ValueError("replay path must match the manifest source_file")
    if (manifest.bid_field, manifest.ask_field) != ("bid", "ask"):
        raise ValueError("CSV replay currently requires manifest bid_field=bid and ask_field=ask")
    expected_source = f"{manifest.provider}:{manifest.feed_id}"
    coverage_start = datetime.fromisoformat(manifest.coverage_start.replace("Z", "+00:00"))
    coverage_end = datetime.fromisoformat(manifest.coverage_end_exclusive.replace("Z", "+00:00"))
    engine = IntegratedDecisionEngine(config)
    actions: Counter[str] = Counter()
    reasons: Counter[str] = Counter()
    rows_seen = processed = rejected = 0
    first_timestamp = last_timestamp = None
    source = None
    final_decision = None

    for row in iter_xauusd_csv(dataset_file, default_source=expected_source):
        rows_seen += 1
        if row.tick is None:
            rejected += 1
            continue
        tick = row.tick
        if source is None:
            source = tick.source
        elif tick.source != source:
            raise ValueError("CSV replay must contain exactly one provider/feed")
        if tick.source != expected_source:
            raise ValueError("CSV row source differs from the manifest provider/feed identity")
        if not coverage_start <= tick.timestamp < coverage_end:
            raise ValueError("CSV quote timestamp falls outside manifest coverage")
        decision = engine.update(tick)
        first_timestamp = first_timestamp or tick.timestamp
        last_timestamp = tick.timestamp
        actions[decision.action] += 1
        reasons[decision.reason] += 1
        final_decision = asdict(decision)
        processed += 1

    return ReplaySummary(
        source=source,
        rows_seen=rows_seen,
        ticks_processed=processed,
        rows_rejected=rejected,
        first_timestamp=first_timestamp,
        last_timestamp=last_timestamp,
        actions=dict(sorted(actions.items())),
        reasons=dict(sorted(reasons.items())),
        final_decision=final_decision,
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Replay a chronological XAUUSD bid/ask CSV through XAMI intelligence."
    )
    parser.add_argument("manifest_path", help="Approved dataset manifest JSON path")
    args = parser.parse_args()
    manifest = DatasetManifest.load(args.manifest_path)
    summary = replay_csv(
        Path(args.manifest_path).resolve().parent / manifest.source_file,
        manifest_path=args.manifest_path,
    )
    print(json.dumps(asdict(summary), default=str, indent=2))


if __name__ == "__main__":
    main()
