from datetime import datetime, timedelta, timezone
import hashlib
import json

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


def make_manifest(path, *, rights_status="research_approved"):
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    manifest = {
        "dataset_id": "fixture-xauusd",
        "instrument": "XAUUSD",
        "market_type": "spot_otc",
        "provider": "test-provider",
        "feed_id": "test-feed",
        "source_description": "Synthetic test fixture; not market data",
        "file_format": "csv",
        "timestamp_timezone": "UTC",
        "timestamp_precision": "second",
        "coverage_start": start.isoformat(),
        "coverage_end_exclusive": (start + timedelta(days=1)).isoformat(),
        "bid_field": "bid",
        "ask_field": "ask",
        "license_name": "Test fixture only",
        "license_url": "https://example.com/test-license",
        "rights_status": rights_status,
        "rights_evidence": "Synthetic test fixture; no third-party data",
        "attribution_required": False,
        "redistribution_allowed": False,
        "source_file": "gold.csv",
        "source_sha256": digest,
    }
    manifest_path = path.parent / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    return manifest_path


def test_replay_csv_streams_and_reports_invalid_rows(tmp_path):
    path = tmp_path / "gold.csv"
    lines = ["timestamp,bid,ask,source"]
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    for i in range(65):
        stamp = (start + timedelta(seconds=i)).isoformat()
        price = 2000 + i * 0.2
        lines.append(f"{stamp},{price},{price + 0.1},test-provider:test-feed")
    lines.insert(3, "not-a-time,broken,row,test-provider:test-feed")
    path.write_text("\\n".join(lines), encoding="utf-8")
    manifest_path = make_manifest(path)

    result = replay_csv(path, manifest_path=manifest_path)
    assert result.rows_seen == 66
    assert result.ticks_processed == 65
    assert result.rows_rejected == 1
    assert result.actions["BUY"] == 5
    assert result.final_decision["paper_only"] is True


def test_replay_csv_requires_approved_rights_and_verified_hash(tmp_path):
    path = tmp_path / "gold.csv"
    path.write_text(
        "timestamp,bid,ask\\n2026-01-01T00:00:00Z,2000,2000.1\\n",
        encoding="utf-8",
    )
    manifest_path = make_manifest(path, rights_status="pending_review")
    with pytest.raises(PermissionError, match="not approved"):
        replay_csv(path, manifest_path=manifest_path)

    manifest_path = make_manifest(path)
    path.write_text(path.read_text(encoding="utf-8") + "# changed\\n", encoding="utf-8")
    with pytest.raises(ValueError, match="SHA-256"):
        replay_csv(path, manifest_path=manifest_path)
