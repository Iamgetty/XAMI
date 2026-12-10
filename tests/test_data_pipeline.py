from datetime import datetime, timedelta, timezone

import pytest

from app.data.csv_ingest import iter_xauusd_csv, read_xauusd_csv
from app.data.features import MultiHorizonFeatureEngine
from app.data.quality import QualityConfig, TickQualityMonitor
from app.data.replay import replay_ticks
from app.data.sqlite_store import SQLiteTickStore
from app.market_state import MarketStateEstimator
from app.models import Tick


def tick(second, price=2000.0, source="feed-a", spread=0.1):
    return Tick(
        symbol="XAUUSD",
        source=source,
        timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=second),
        bid=price - spread / 2,
        ask=price + spread / 2,
    )


def test_csv_ingestion_requires_source_and_rejects_bad_rows(tmp_path):
    csv_file = tmp_path / "quotes.csv"
    csv_file.write_text(
        "timestamp,bid,ask,symbol,source\n"
        "2026-01-01T00:00:00Z,2000,2000.1,XAUUSD,feed-a\n"
        "2026-01-01T00:00:01Z,2000.2,2000.1,XAUUSD,feed-a\n"
        "2026-01-01T00:00:02Z,2000,2000.1,EURUSD,feed-a\n",
        encoding="utf-8",
    )
    result = read_xauusd_csv(csv_file)
    assert result.accepted_count == 1
    assert len(result.rejected_rows) == 2


def test_csv_ingestion_can_supply_source_outside_file(tmp_path):
    csv_file = tmp_path / "quotes.csv"
    csv_file.write_text(
        "timestamp,bid,ask\n2026-01-01T00:00:00Z,2000,2000.1\n",
        encoding="utf-8",
    )
    result = read_xauusd_csv(csv_file, default_source="broker-demo")
    assert result.accepted_count == 1
    assert result.ticks[0].source == "broker-demo"


def test_csv_stream_yields_rows_incrementally(tmp_path):
    csv_file = tmp_path / "quotes.csv"
    csv_file.write_text(
        "timestamp,bid,ask,source\n"
        "2026-01-01T00:00:00Z,2000,2000.1,feed-a\n"
        "bad-time,2000,2000.1,feed-a\n",
        encoding="utf-8",
    )
    rows = iter_xauusd_csv(csv_file)
    first = next(rows)
    second = next(rows)
    assert first.tick is not None
    assert second.tick is None
    assert second.line_number == 3


def test_sqlite_store_is_idempotent_and_source_scoped(tmp_path):
    store = SQLiteTickStore(tmp_path / "ticks.db")
    batch = [tick(0), tick(1), tick(2, source="feed-b")]
    assert store.insert_many(batch) == 3
    assert store.insert_many(batch) == 0
    assert store.count() == 3
    assert len(list(store.iter_ticks("feed-a"))) == 2


def test_replay_rejects_mixed_sources():
    with pytest.raises(ValueError, match="one provider"):
        list(replay_ticks([tick(0), tick(1, source="feed-b")]))


def test_replay_rejects_out_of_order():
    with pytest.raises(ValueError, match="chronological"):
        list(replay_ticks([tick(1), tick(0)]))


def test_feature_engine_only_emits_horizons_when_warmed():
    engine = MultiHorizonFeatureEngine()
    first = engine.update(tick(0))
    assert first.return_1_tick_bps is None
    second = engine.update(tick(1, 2001))
    assert second.return_1_tick_bps is not None
    assert second.return_5_tick_bps is None


def test_feature_engine_rejects_mixed_sources():
    engine = MultiHorizonFeatureEngine()
    engine.update(tick(0))
    with pytest.raises(ValueError, match="one source"):
        engine.update(tick(1, source="feed-b"))


def test_market_state_estimator_rejects_mixed_sources():
    estimator = MarketStateEstimator()
    estimator.update(tick(0))
    with pytest.raises(ValueError, match="one provider"):
        estimator.update(tick(1, source="feed-b"))


def test_quality_monitor_flags_duplicates_gaps_and_jumps():
    monitor = TickQualityMonitor(QualityConfig(max_gap_seconds=2, max_jump_bps=5))
    report = monitor.inspect([tick(0), tick(0), tick(5), tick(6, price=2020)])
    assert report.rows_seen == 4
    assert report.duplicate_rows == 1
    assert report.long_gaps == 1
    assert report.large_price_jumps == 1


def test_quality_monitor_does_not_silently_drop_flagged_wide_spread():
    report = TickQualityMonitor(QualityConfig(max_spread_bps=0.1)).inspect([tick(0, spread=1.0)])
    assert report.wide_spreads == 1
    assert report.accepted == 1
