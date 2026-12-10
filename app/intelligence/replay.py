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
    default_source: str | None = None,
    config: DecisionConfig | None = None,
) -> ReplaySummary:
    """Stream a CSV dataset and report rejected rows separately from decisions."""
    engine = IntegratedDecisionEngine(config)
    actions: Counter[str] = Counter()
    reasons: Counter[str] = Counter()
    rows_seen = processed = rejected = 0
    first_timestamp = last_timestamp = None
    source = None
    final_decision = None

    for row in iter_xauusd_csv(path, default_source=default_source):
        rows_seen += 1
        if row.tick is None:
            rejected += 1
            continue
        tick = row.tick
        if source is None:
            source = tick.source
        elif tick.source != source:
            raise ValueError("CSV replay must contain exactly one provider/feed")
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
    parser.add_argument("csv_path", help="CSV with timestamp,bid,ask columns")
    parser.add_argument("--source", default=None, help="Provider/feed ID if CSV omits source")
    args = parser.parse_args()
    summary = replay_csv(args.csv_path, default_source=args.source)
    print(json.dumps(asdict(summary), default=str, indent=2))


if __name__ == "__main__":
    main()
