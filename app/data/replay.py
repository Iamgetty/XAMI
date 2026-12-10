from collections.abc import Iterable, Iterator

from app.models import Tick


def replay_ticks(ticks: Iterable[Tick]) -> Iterator[Tick]:
    """Yield a single source's ticks in input order; fail on time disorder."""
    previous = None
    source = None
    for tick in ticks:
        if source is None:
            source = tick.source
        elif tick.source != source:
            raise ValueError("replay requires exactly one provider/source stream")
        if previous is not None and tick.timestamp <= previous:
            raise ValueError("replay input must be strictly chronological")
        previous = tick.timestamp
        yield tick
