import hashlib, json
import pytest
from app.data.provenance import DatasetManifest, RightsStatus

def manifest(**overrides):
    values = {
        "dataset_id":"xauusd-example-001","instrument":"XAUUSD","market_type":"spot_otc",
        "provider":"Example provider","feed_id":"example-gold-feed",
        "source_description":"Provider-labelled spot gold bid/ask quotes","file_format":"csv",
        "timestamp_timezone":"UTC","timestamp_precision":"milliseconds",
        "coverage_start":"2025-01-01T00:00:00Z","coverage_end_exclusive":"2025-02-01T00:00:00Z",
        "bid_field":"bid","ask_field":"ask","license_name":"Example research license",
        "license_url":"https://example.com/license","rights_status":"pending_review",
        "rights_evidence":"Not yet reviewed","attribution_required":True,
        "redistribution_allowed":False,"source_file":"quotes.csv",
        "source_sha256":hashlib.sha256(b"sample").hexdigest(),"notes":""
    }
    values.update(overrides)
    return values

def test_manifest_accepts_complete_xauusd_provenance():
    item=DatasetManifest.from_dict(manifest())
    assert item.instrument=="XAUUSD"
    assert item.rights_status==RightsStatus.PENDING_REVIEW

def test_manifest_rejects_non_xauusd_and_non_utc():
    with pytest.raises(ValueError,match="XAUUSD"):
        DatasetManifest.from_dict(manifest(instrument="GC"))
    with pytest.raises(ValueError,match="UTC"):
        DatasetManifest.from_dict(manifest(timestamp_timezone="America/New_York"))

def test_manifest_rejects_invalid_coverage_and_checksum():
    with pytest.raises(ValueError,match="after"):
        DatasetManifest.from_dict(manifest(coverage_end_exclusive="2024-12-31T00:00:00Z"))
    with pytest.raises(ValueError,match="SHA-256"):
        DatasetManifest.from_dict(manifest(source_sha256="bad"))

def test_pending_rights_cannot_be_used_for_research():
    with pytest.raises(PermissionError,match="not approved"):
        DatasetManifest.from_dict(manifest()).require_research_approval()

def test_approved_rights_require_evidence():
    with pytest.raises(ValueError,match="evidence"):
        DatasetManifest.from_dict(manifest(rights_status="research_approved",rights_evidence=""))
    item=DatasetManifest.from_dict(manifest(
        rights_status="research_approved",
        rights_evidence="Reviewed agreement; internal approval record"
    ))
    item.require_research_approval()

def test_file_checksum_verification(tmp_path):
    data=b"timestamp,bid,ask\n2025-01-01T00:00:00Z,2600,2600.1\n"
    (tmp_path/"quotes.csv").write_bytes(data)
    item=DatasetManifest.from_dict(manifest(source_sha256=hashlib.sha256(data).hexdigest()))
    assert item.verify_file(tmp_path)==hashlib.sha256(data).hexdigest()
    (tmp_path/"quotes.csv").write_bytes(b"changed")
    with pytest.raises(ValueError,match="SHA-256"):
        item.verify_file(tmp_path)

def test_manifest_loads_json(tmp_path):
    path=tmp_path/"manifest.json"
    path.write_text(json.dumps(manifest()),encoding="utf-8")
    assert DatasetManifest.load(path).dataset_id=="xauusd-example-001"

def test_manifest_rejects_non_boolean_rights_flags():
    with pytest.raises(ValueError, match="booleans"):
        DatasetManifest.from_dict(manifest(attribution_required="yes"))
    with pytest.raises(ValueError, match="booleans"):
        DatasetManifest.from_dict(manifest(redistribution_allowed=1))

@pytest.mark.parametrize("source_file", ["../outside.csv", "/tmp/outside.csv"])
def test_checksum_verification_rejects_paths_outside_root(tmp_path, source_file):
    item = DatasetManifest.from_dict(manifest(source_file=source_file))
    with pytest.raises(ValueError, match="inside the dataset root"):
        item.verify_file(tmp_path)

def test_checksum_verification_rejects_symlink_escape(tmp_path):
    outside = tmp_path.parent / "outside-xami-dataset.csv"
    outside.write_bytes(b"not inside the dataset root")
    try:
        (tmp_path / "escape.csv").symlink_to(outside)
    except OSError as exc:
        # Windows requires Developer Mode or elevated privileges to create
        # symlinks. Keep the security test active where the OS permits them.
        if getattr(exc, "winerror", None) == 1314 or isinstance(exc, PermissionError):
            pytest.skip("symlink creation requires Windows Developer Mode or elevated privileges")
        raise
    item = DatasetManifest.from_dict(manifest(source_file="escape.csv"))
    with pytest.raises(ValueError, match="inside the dataset root"):
        item.verify_file(tmp_path)
