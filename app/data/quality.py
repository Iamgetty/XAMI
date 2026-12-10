from dataclasses import asdict, dataclass
from datetime import timedelta
from typing import Iterable

from app.models import Tick


@dataclass(frozen=True)
class QualityConfig:
    max_gap_seconds: float = 30.0
    max_jump_bps: float = 100.0
    max_spread_bps: float = 50.0


@dataclass
class QualityReport:
    rows_seen: int = 0
    accepted: int = 0
    duplicate_rows: int = 0
    out_of_order_rows: int = 0
    long_gaps: int = 0
    large_price_jumps: int = 0
    wide_spreads: int = 0

    def to_dict(self) -> dict:
        return asdict(self)


class TickQualityMonitor:
    """Flags suspicious observations; it never silently rewrites market data."""

    def __init__(self, config: QualityConfig | None = None):
        self.config = config or QualityConfig()

    def inspect(self, ticks: Iterable[Tick]) -> QualityReport:
        report = QualityReport()
        previous: Tick | None = None
        seen: set[tuple] = set()

        for tick in ticks:
            report.rows_seen += 1
            identity = (tick.source, tick.timestamp, tick.bid, tick.ask)
            if identity in seen:
                report.duplicate_rows += 1
                continue
            seen.add(identity)

            if previous is not None:
                if tick.timestamp <= previous.timestamp:
                    report.out_of_order_rows += 1
                    continue

                gap = (tick.timestamp - previous.timestamp).total_seconds()
                if gap > self.config.max_gap_seconds:
                    report.long_gaps += 1

                jump_bps = abs((tick.mid - previous.mid) / previous.mid) * 10_000
                if jump_bps > self.config.max_jump_bps:
                    report.large_price_jumps += 1

            spread_bps = (tick.spread / tick.mid) * 10_000
            if spread_bps > self.config.max_spread_bps:
                report.wide_spreads += 1

            report.accepted += 1
            previous = tick

        return report
