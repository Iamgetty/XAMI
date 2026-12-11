from datetime import datetime, timedelta, timezone
import hashlib
import json

import pytest

from app.evaluation.approved_walk_forward import evaluate_approved_csv
from app.evaluation.engine import EvaluationConfig


def approved_csv(tmp_path, *, rights_status="research_approved"):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    rows = ["timestamp,bid,ask"]
    for i in range(80):
        stamp = (start + timedelta(seconds=i)).isoformat()
        bid = 2000 + i * 0.1
        rows.append(f"{stamp},{bid},{bid + 0.1}")
    payload = ("\n".join(rows) + "\n").encode()
    (tmp_path / "ticks.csv").write_bytes(payload)
    manifest = {
        "dataset_id": "walk-forward-test",
        "instrument": "XAUUSD",
        "market_type": "spot_otc",
        "provider": "fixture",
        "feed_id": "fixture-gold",
        "source_description": "Synthetic test fixture",
        "file_format": "csv",
        "timestamp_timezone": "UTC",
        "timestamp_precision": "second",
        "coverage_start": start.isoformat(),
        "coverage_end_exclusive": (start + timedelta(days=1)).isoformat(),
        "bid_field": "bid",
        "ask_field": "ask",
        "license_name": "Synthetic fixture",
        "license_url": "https://example.com/license",
        "rights_status": rights_status,
        "rights_evidence": "Synthetic fixture only",
        "attribution_required": False,
        "redistribution_allowed": False,
        "source_file": "ticks.csv",
        "source_sha256": hashlib.sha256(payload).hexdigest(),
    }
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return path


def test_approved_runner_produces_folds_and_separate_holdout(tmp_path):
    manifest = approved_csv(tmp_path)
    report = evaluate_approved_csv(
        manifest,
        initial_train_size=50,
        test_size=5,
        step_size=5,
        holdout_size=10,
        evaluation_config=EvaluationConfig(max_spread=1.0),
    )
    assert report["status"] == "completed_paper_evaluation"
    assert report["paper_only"] is True
    assert report["profitability_claim"] is False
    assert report["dataset"]["quotes"] == 80
    assert report["partition"]["fold_count"] == 4
    assert len(report["folds"]) == 4
    assert report["untouched_holdout"]["start"] == 70
    assert report["untouched_holdout"]["end_exclusive"] == 80


def test_approved_runner_refuses_pending_rights(tmp_path):
    manifest = approved_csv(tmp_path, rights_status="pending_review")
    with pytest.raises(PermissionError, match="not approved"):
        evaluate_approved_csv(
            manifest,
            initial_train_size=50,
            test_size=5,
            step_size=5,
            holdout_size=10,
        )


def test_approved_runner_refuses_hash_mismatch(tmp_path):
    manifest = approved_csv(tmp_path)
    with (tmp_path / "ticks.csv").open("a", encoding="utf-8") as handle:
        handle.write("2026-01-02T00:00:00+00:00,2000,2000.1\n")
    with pytest.raises(ValueError, match="SHA-256"):
        evaluate_approved_csv(
            manifest,
            initial_train_size=50,
            test_size=5,
            step_size=5,
            holdout_size=10,
        )
