import argparse
import csv
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import ValidationError

from app.models import Tick


@dataclass
class CsvIngestionResult:
    ticks: list[Tick] = field(default_factory=list)
    rejected_rows: list[dict] = field(default_factory=list)

    @property
    def accepted_count(self) -> int:
        return len(self.ticks)


def read_xauusd_csv(path: str | Path, default_source: str | None = None) -> CsvIngestionResult:
    """Read CSV columns: timestamp,bid,ask; optional symbol and source columns."""
    result = CsvIngestionResult()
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
                result.ticks.append(tick)
            except (ValueError, TypeError, ValidationError) as exc:
                result.rejected_rows.append({"line": line_number, "error": str(exc), "row": row})
    return result


def main():
    parser = argparse.ArgumentParser(description="Validate and inspect an XAUUSD tick CSV.")
    parser.add_argument("csv_path")
    parser.add_argument("--source", default=None, help="Provider/feed identifier if absent from CSV")
    args = parser.parse_args()
    result = read_xauusd_csv(args.csv_path, default_source=args.source)
    print({
        "accepted": result.accepted_count,
        "rejected": len(result.rejected_rows),
        "first_timestamp": result.ticks[0].timestamp.isoformat() if result.ticks else None,
        "last_timestamp": result.ticks[-1].timestamp.isoformat() if result.ticks else None,
    })
    for rejected in result.rejected_rows[:20]:
        print(rejected)


if __name__ == "__main__":
    main()
