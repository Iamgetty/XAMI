from datetime import datetime, timezone
import pytest

from app.intelligence.macro_driver_context import MacroDriverContext
from app.intelligence.macro_event_context import MacroEventCalendar
from app.intelligence.research_archive_bundle import ResearchArchiveSnapshot
from app.intelligence.research_context_features import (\n    ResearchContextFeatureBuilder,\n    ResearchContextPipeline,\n)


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


def test_etf_streams_keep_their_own_exchange_session_identity():
    from datetime import timedelta
    from app.intelligence.etf_sessions import ETFExchangeSession, ETFQuote

    now = datetime(2026, 12, 12, 12, tzinfo=timezone.utc)
    opens = now - timedelta(minutes=5)
    closes = now + timedelta(minutes=5)
    session_a = ETFExchangeSession("NYSE-A", opens, closes, "calendar-a")
    session_b = ETFExchangeSession("NYSE-B", opens, closes, "calendar-b")
    quote_a = ETFQuote(
        "provider-a", "feed-a", "GLD", now, now, "200", "200.1",
        "USD", "USD/share", "1", "adjustment-a",
        "research_approved", "rights-a", session_id="NYSE-A",
    )
    quote_b = ETFQuote(
        "provider-b", "feed-b", "IAU", now, now, "50", "50.1",
        "USD", "USD/share", "1", "adjustment-b",
        "research_approved", "rights-b", session_id="NYSE-B",
    )
    archive = ResearchArchiveSnapshot(
        event_time=now,
        availability_time=now,
        gold="gold-replay",
        macro_drivers=MacroDriverContext(),
        macro_calendar_events=(),
        etf_quotes=(quote_a, quote_b),
        etf_sessions=(session_a, session_b),
        futures_quotes=(),
        futures_contracts=(),
    )

    result = ResearchContextFeatureBuilder(gold_builder=GoldBuilder()).build(archive)

    assert {item.session_id for item in result.etfs} == {"NYSE-A", "NYSE-B"}
    assert all(item.quote_status == "READY" for item in result.etfs)


def test_pipeline_runs_archive_replay_then_feature_builder_at_one_cutoff():
    archive = make_archive()

    class Bundle:
        def __init__(self):
            self.kwargs = None

        def replay(self, streams, **kwargs):
            self.kwargs = (tuple(streams), kwargs)
            return archive

    class Builder:
        def __init__(self):
            self.received = None

        def build(self, value, **kwargs):
            self.received = (value, kwargs)
            return "diagnostic-features"

    bundle = Bundle()
    builder = Builder()
    pipeline = ResearchContextPipeline(archive_bundle=bundle, feature_builder=builder)
    result = pipeline.run(
        ("gold-stream",),
        event_time=archive.event_time,
        availability_time=archive.availability_time,
        replay_options={"max_etf_rows": 25},
        feature_options={"max_etf_streams": 3},
    )

    assert bundle.kwargs == (
        ("gold-stream",),
        {
            "event_time": archive.event_time,
            "availability_time": archive.availability_time,
            "max_etf_rows": 25,
        },
    )
    assert builder.received == (archive, {"max_etf_streams": 3})
    assert result.archive is archive
    assert result.features == "diagnostic-features"
    assert result.diagnostic_only is True
