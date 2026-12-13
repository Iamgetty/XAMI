from datetime import datetime, timedelta, timezone

from app.data.tickfeed_adapter import TickFeedTickPage
from app.data.tickfeed_archive_qualification import run_qualification


UTC = timezone.utc


def test_qualification_runner_uses_bounded_budget_and_persists_checkpoint(tmp_path, monkeypatch):
    monkeypatch.setenv("TICKFEED_API_KEY", "test-key")

    class EmptyAdapter:
        provider = "TickFeed"
        feed_id = "tickfeed-rest-ticks"
        instrument = "XAUUSD"

        def __init__(self, **kwargs):
            assert kwargs["rights_evidence_ref"] == "xami-user-confirmed-tickfeed-supplier-approval"

        def fetch_tick_page(self, *, since, end, limit):
            assert since < end
            assert limit == 100
            return TickFeedTickPage((), False, None, 0)

    monkeypatch.setattr(
        "app.data.tickfeed_archive_qualification.TickFeedRESTAdapter",
        EmptyAdapter,
    )
    end = datetime.now(UTC).replace(microsecond=0)
    result = run_qualification(
        start_time=end - timedelta(minutes=5),
        end_time=end,
        database=tmp_path / "qualification.sqlite",
        page_limit=100,
        max_requests=2,
    )

    assert result["status"] == "no_events_in_requested_window"
    assert result["pipeline_status"] == "no_events"
    assert result["qualification_scope"] == "endpoint_and_archive_pipeline_smoke_test_only"
    assert result["historical_coverage_status"] == "no_events"
    assert result["unique_source_timestamps_this_run"] == 0
    assert result["first_source_timestamp_utc"] is None
    assert result["last_source_timestamp_utc"] is None
    assert result["source_timestamp_span_seconds"] == 0
    assert result["requests_used"] == 1
    assert result["requests_budget"] == 2
    assert result["archived_events_this_run"] == 0
    assert result["checkpoint_committed_after_archive"] is True
    assert result["retention"].startswith("indefinite")
