from datetime import datetime, timezone
import pytest

from app.intelligence.macro_driver_context import MacroDriverContext
from app.intelligence.macro_event_context import MacroEventCalendar
from app.intelligence.research_archive_bundle import ResearchArchiveSnapshot
from app.intelligence.research_context_features import ResearchContextFeatureBuilder


class GoldBuilder:
    def __init__(self):
        self.args = None

    def build(self, replay, **kwargs):
        self.args = (replay, kwargs)
        return "gold-features"


def make_archive():
    now = datetime(2026, 12, 12, 12, tzinfo=timezone.utc)
    return ResearchArchiveSnapshot(
        event_time=now,
        availability_time=now,
        gold="gold-replay",
        macro_drivers=MacroDriverContext(),
        macro_calendar_events=(),
        etf_quotes=(),
        etf_sessions=(),
        futures_quotes=(),
        futures_contracts=(),
    )


def test_builder_composes_domains_at_archive_cutoff_without_coercion():
    archive = make_archive()
    gold = GoldBuilder()
    result = ResearchContextFeatureBuilder(gold_builder=gold).build(archive)

    assert result.gold == "gold-features"
    assert result.macro_drivers.event_time == archive.event_time
    assert result.macro_drivers.availability_time == archive.availability_time
    assert result.macro_calendar.event_time == archive.event_time
    assert result.macro_calendar.availability_time == archive.availability_time
    assert result.etfs == ()
    assert result.futures == ()
    assert result.diagnostic_only is True
    assert gold.args[0] == "gold-replay"


@pytest.mark.parametrize("limit", [0, -1, True, 1.5])
def test_builder_rejects_invalid_domain_capacity_before_processing(limit):
    builder = ResearchContextFeatureBuilder(gold_builder=GoldBuilder())
    with pytest.raises(ValueError, match="max_etf_streams must be a positive integer"):
        builder.build(make_archive(), max_etf_streams=limit)


def test_builder_rejects_non_bundle_input():
    with pytest.raises(TypeError, match="ResearchArchiveSnapshot"):
        ResearchContextFeatureBuilder().build(object())
