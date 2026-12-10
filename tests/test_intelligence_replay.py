from datetime import datetime, timedelta, timezone

import pytest

from app.intelligence.replay import replay_csv, replay_ticks
from app.models import Tick


def ticks(count=65, *, source="historical-feed"):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return [
        Tick(
            symbol="XAUUSD",
            timestamp=start + timedelta(seconds=i),
            bid=2000 + i * 0.2,
            ask=2000 + i * 0.2 + 0.1,
            source=source,
        )
        for i in range(count)
    ]


def test_replay_ticks_counts_decisions_and_preserves_time_bounds():
    result = replay_ticks(ticks())
    assert result.ticks_processed == 65
    assert result.actions["NO_TRADE"] == 60
    assert result.actions["BUY"] == 5
    assert result.first_timestamp == ticks()[0].timestamp
    assert result.last_timestamp == ticks()[-1].timestamp
    assert result.paper_only is True


def test_replay_ticks_rejects_mixed_feeds():
    data = ticks(2) + ticks(1, source="other-feed")
    with pytest.raises(ValueError, match="exactly one"):
        replay_ticks(data)


def test_replay_ticks_rejects_non_chronological_quotes():
    data = ticks(3)
    with pytest.raises(ValueError, match="chronological"):
        replay_ticks([data[0], data[2], data[1]])


def test_replay_csv_streams_and_reports_invalid_rows(tmp_path):
    path = tmp_path / "gold.csv"
    lines = ["timestamp,bid,ask,source"]
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    for i in range(65):
        stamp = (start + timedelta(seconds=i)).isoformat()
        price = 2000 + i * 0.2
        lines.append(f"{stamp},{price},{price + 0.1},historical-feed")
    lines.insert(3, "not-a-time,broken,row,historical-feed")
    path.write_text("\\n".join(lines), encoding="utf-8")

    result = replay_csv(path)
    assert result.rows_seen == 66
    assert result.ticks_processed == 65
    assert result.rows_rejected == 1
    assert result.actions["BUY"] == 5
    assert result.final_decision["paper_only"] is True
