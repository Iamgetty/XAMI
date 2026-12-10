"""Dataset provenance contracts for licensed XAUUSD research inputs."""
from __future__ import annotations
import hashlib, json
from dataclasses import asdict, dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any

class RightsStatus(str, Enum):
    PENDING_REVIEW = "pending_review"
    RESEARCH_APPROVED = "research_approved"
    COMMERCIAL_APPROVED = "commercial_approved"
    REJECTED = "rejected"

@dataclass(frozen=True)
class DatasetManifest:
    dataset_id: str
    instrument: str
    market_type: str
    provider: str
    feed_id: str
    source_description: str
    file_format: str
    timestamp_timezone: str
    timestamp_precision: str
    coverage_start: str
    coverage_end_exclusive: str
    bid_field: str
    ask_field: str
    license_name: str
    license_url: str
    rights_status: RightsStatus
    rights_evidence: str
    attribution_required: bool
    redistribution_allowed: bool
    source_file: str
    source_sha256: str
    notes: str = ""

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "DatasetManifest":
        values = dict(raw)
        try:
            values["rights_status"] = RightsStatus(values["rights_status"])
            item = cls(**values)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"invalid dataset manifest: {exc}") from exc
        item.validate()
        return item

    @classmethod
    def load(cls, path: str | Path) -> "DatasetManifest":
        with Path(path).open("r", encoding="utf-8") as handle:
            raw = json.load(handle)
        if not isinstance(raw, dict):
            raise ValueError("dataset manifest root must be a JSON object")
        return cls.from_dict(raw)

    def validate(self) -> None:
        for name in ("dataset_id","provider","feed_id","source_description","file_format",
                     "timestamp_timezone","timestamp_precision","bid_field","ask_field",
                     "license_name","license_url","rights_evidence","source_file"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must not be empty")
        if not isinstance(self.coverage_start, str) or not isinstance(self.coverage_end_exclusive, str):
            raise ValueError("coverage bounds must be ISO-8601 timestamp strings")
        if type(self.attribution_required) is not bool or type(self.redistribution_allowed) is not bool:
            raise ValueError("attribution_required and redistribution_allowed must be booleans")
        if self.instrument != "XAUUSD":
            raise ValueError("XAMI dataset instrument must be XAUUSD")
        if self.market_type not in {"spot_otc","broker_cfd","other_spot"}:
            raise ValueError("market_type must identify a spot/OTC gold feed")
        if self.bid_field == self.ask_field:
            raise ValueError("bid_field and ask_field must be different")
        if self.timestamp_timezone.upper() != "UTC":
            raise ValueError("research dataset timestamps must be normalized to UTC")
        try:
            start = datetime.fromisoformat(self.coverage_start.replace("Z","+00:00"))
            end = datetime.fromisoformat(self.coverage_end_exclusive.replace("Z","+00:00"))
        except ValueError as exc:
            raise ValueError("coverage bounds must be ISO-8601 timestamps") from exc
        if start.tzinfo is None or end.tzinfo is None:
            raise ValueError("coverage bounds must include timezone offsets")
        if start.utcoffset().total_seconds() != 0 or end.utcoffset().total_seconds() != 0:
            raise ValueError("coverage bounds must be UTC")
        if end <= start:
            raise ValueError("coverage_end_exclusive must be after coverage_start")
        digest = self.source_sha256.lower()
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError("source_sha256 must be a 64-character hexadecimal SHA-256")
        if not self.license_url.startswith(("https://","http://")):
            raise ValueError("license_url must be an HTTP(S) URL")
        if self.rights_status in {RightsStatus.RESEARCH_APPROVED,RightsStatus.COMMERCIAL_APPROVED} and not self.rights_evidence.strip():
            raise ValueError("approved rights require recorded evidence")

    def require_research_approval(self) -> None:
        self.validate()
        if self.rights_status not in {RightsStatus.RESEARCH_APPROVED,RightsStatus.COMMERCIAL_APPROVED}:
            raise PermissionError("dataset rights are not approved for research")

    def verify_file(self, root: str | Path = ".") -> str:
        root_path = Path(root).resolve()
        path = (root_path / self.source_file).resolve()
        try:
            path.relative_to(root_path)
        except ValueError as exc:
            raise ValueError("source_file must resolve inside the dataset root") from exc
        if not path.is_file():
            raise FileNotFoundError(f"dataset file not found: {path}")
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        actual = digest.hexdigest()
        if actual != self.source_sha256.lower():
            raise ValueError("dataset SHA-256 does not match manifest")
        return actual

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["rights_status"] = self.rights_status.value
        return result
