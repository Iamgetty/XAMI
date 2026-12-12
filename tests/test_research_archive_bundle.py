from datetime import datetime, timedelta, timezone
import pytest

from app.intelligence.research_archive_bundle import ResearchArchiveBundle


class GoldReplay:
    def __init__(self):
        self.kwargs = None

    def replay(self, streams, **kwargs):
        self.kwargs = kwargs
        return "gold-result"


class MacroArchive:
    def __init__(self):
        self.driver_kwargs = None
        self.calendar_kwargs = None

    def load_driver_context(self, **kwargs):
        self.driver_kwargs = kwargs
        return "macro-driver-result"

    def load_calendar_events(self, **kwargs):
        self.calendar_kwargs = kwargs
        return ("calendar-event",)


class InstrumentArchive:
    def __init__(self):
        self.etf_kwargs = None
        self.future_kwargs = None

    def load_etf(self, **kwargs):
        self.etf_kwargs = kwargs
        return ("etf-quote",), ("etf-session",)

    def load_futures(self, **kwargs):
        self.future_kwargs = kwargs
        return ("future-quote",), ("future-contract",)


def make_bundle():
    gold, macro, instruments = GoldReplay(), MacroArchive(), InstrumentArchive()
    return ResearchArchiveBundle(
        gold_replayer=gold,
        macro_archive=macro,
        instrument_archive=instruments,
    ), gold, macro, instruments


def test_bundle_uses_identical_causal_cutoffs_without_coercing_domains():
    bundle, gold, macro, instruments = make_bundle()
    event_time = datetime(2026, 12, 12, 10, tzinfo=timezone.utc)
    availability_time = event_time + timedelta(milliseconds=250)
    lookback = timedelta(minutes=3)

    result = bundle.replay(
        ("gold-stream",),
        event_time=event_time,
        availability_time=availability_time,
        lookback=lookback,
    )

    assert result.event_time == event_time
    assert result.availability_time == availability_time
    assert result.gold == "gold-result"
    assert result.macro_drivers == "macro-driver-result"
    assert result.macro_calendar_events == ("calendar-event",)
    assert result.etf_quotes == ("etf-quote",)
    assert result.etf_sessions == ("etf-session",)
    assert result.futures_quotes == ("future-quote",)
    assert result.futures_contracts == ("future-contract",)
    assert result.diagnostic_only is True

    for kwargs in (
        gold.kwargs,
        macro.driver_kwargs,
        instruments.etf_kwargs,
        instruments.future_kwargs,
    ):
        assert kwargs["event_time"] == event_time
        assert kwargs["availability_time"] == availability_time
    assert macro.calendar_kwargs["availability_time"] == availability_time
    assert gold.kwargs["lookback"] == lookback
    assert macro.driver_kwargs["lookback"] == lookback


def test_bundle_rejects_naive_cutoff_before_reading_any_archive():
    bundle, gold, macro, instruments = make_bundle()
    with pytest.raises(ValueError, match="event_time must be timezone-aware"):
        bundle.replay(
            (),
            event_time=datetime(2026, 12, 12, 10),
            availability_time=datetime(2026, 12, 12, 10, tzinfo=timezone.utc),
        )
    assert gold.kwargs is None
    assert macro.driver_kwargs is None
    assert instruments.etf_kwargs is None


@pytest.mark.parametrize("limit", [0, -1, True, 1.5])
def test_bundle_rejects_invalid_archive_capacity(limit):
    bundle, gold, macro, instruments = make_bundle()
    now = datetime(2026, 12, 12, 10, tzinfo=timezone.utc)
    with pytest.raises(ValueError, match="max_etf_rows must be a positive integer"):
        bundle.replay(
            (),
            event_time=now,
            availability_time=now,
            max_etf_rows=limit,
        )
    assert gold.kwargs is None
    assert macro.driver_kwargs is None
    assert instruments.etf_kwargs is None
