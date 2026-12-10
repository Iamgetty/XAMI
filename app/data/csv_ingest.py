import argparse
import csv
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

from pydantic import ValidationError

from app.data.sqlite_store import SQLiteTickStore
from app.models import Tick


@dataclass
class CsvRowResult:
    line_number: int
    tick: Tick | None = None
    error: str | None = None
    raw_row: dict | None = None


@dataclass
class CsvIngestionResult:
    ticks: list[Tick] = field(default_factory=list)
    rejected_rows: list[dict] = field(default_factory=list)

    @property
    def accepted_count(self) -> int:
        return len(self.ticks)


def iter_xauusd_csv(
    path: str | Path, default_source: str | None = None
) -> Iterator[CsvRowResult]:
    """Stream CSV rows; required columns timestamp,bid,ask; optional symbol,source."""
    with Path(path).open("r", newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        required = {"timestamp", "bid", "ask"}
        if not reader.fieldnames or not required.issubset(set(reader.fieldnames)):
            raise ValueError("CSV must contain timestamp,bid,ask columns")

        for line_number, row in enumerate(reader, start=2):
            try:
                source = (row.get("source") or default_source or "").strip()
                if not source:
                    raise ValueError("source is required (CSV source column or default_source)")
                tick = Tick(
                    symbol=(row.get("symbol") or "XAUUSD").strip().upper(),
                    timestamp=row["timestamp"],
                    bid=float(row["bid"]),
                    ask=float(row["ask"]),
                    source=source,
                )
                yield CsvRowResult(line_number=line_number, tick=tick, raw_row=row)
            except (ValueError, TypeError, ValidationError) as exc:
                yield CsvRowResult(
                    line_number=line_number, error=str(exc), raw_row=row
                )


def read_xauusd_csv(path: str | Path, default_source: str | None = None) -> CsvIngestionResult:
    """Convenience collector for small files and tests; use streaming CLI for large files."""
    result = CsvIngestionResult()
    for row in iter_xauusd_csv(path, default_source):
        if row.tick is not None:
            result.ticks.append(row.tick)
        else:
            result.rejected_rows.append({
                "line": row.line_number, "error": row.error, "row": row.raw_row
            })
    return result


def main():
    parser = argparse.ArgumentParser(description="Import validated XAUUSD CSV ticks into SQLite.")
    parser.add_argument("csv_path")
    parser.add_argument("--source", default=None, help="Provider/feed identifier if absent from CSV")
    parser.add_argument("--db", default="xami_ticks.sqlite3", help="Local SQLite database path")
    parser.add_argument("--batch-size", type=int, default=5000)
    args = parser.parse_args()
    if args.batch_size < 1:
        parser.error("--batch-size must be at least 1")

    store = SQLiteTickStore(args.db)
    batch: list[Tick] = []
    accepted = rejected = inserted = 0
    first_timestamp = last_timestamp = None

    for row in iter_xauusd_csv(args.csv_path, default_source=args.source):
        if row.tick is None:
            rejected += 1
            if rejected <= 20:
                print({"line": row.line_number, "error": row.error, "row": row.raw_row})
            continue
        accepted += 1
        first_timestamp = first_timestamp or row.tick.timestamp.isoformat()
        last_timestamp = row.tick.timestamp.isoformat()
        batch.append(row.tick)
        if len(batch) >= args.batch_size:
            inserted += store.insert_many(batch)
            batch.clear()

    if batch:
        inserted += store.insert_many(batch)

    print({
        "rows_accepted": accepted,
        "rows_rejected": rejected,
        "rows_inserted": inserted,
        "duplicates_skipped": accepted - inserted,
        "first_timestamp": first_timestamp,
        "last_timestamp": last_timestamp,
        "database": args.db,
    })


if __name__ == "__main__":
    main()
