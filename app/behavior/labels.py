from dataclasses import dataclass
from app.models import Tick


@dataclass(frozen=True)
class OutcomeLabel:
    start_index: int
    horizon_ticks: int
    future_return_bps: float
    outcome: str


def label_future_outcome(ticks: list[Tick], start_index: int, horizon_ticks: int,
                         threshold_bps: float = 5.0) -> OutcomeLabel:
    """Offline-only labeler; do not import into the live decision path."""
    if start_index < 0 or horizon_ticks < 1 or start_index + horizon_ticks >= len(ticks):
        raise ValueError("requested future horizon is not available")
    sample = ticks[start_index:start_index + horizon_ticks + 1]
    if len({item.source for item in sample}) != 1:
        raise ValueError("labels cannot cross provider streams")
    if any(sample[i].timestamp >= sample[i + 1].timestamp for i in range(len(sample) - 1)):
        raise ValueError("label data must be strictly chronological")
    start, end = sample[0].mid, sample[-1].mid
    result = ((end - start) / start) * 10_000
    outcome = "UP" if result >= threshold_bps else "DOWN" if result <= -threshold_bps else "NEUTRAL"
    return OutcomeLabel(start_index, horizon_ticks, result, outcome)
