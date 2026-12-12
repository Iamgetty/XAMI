"""Read-only TickFeed REST adapter for independently sourced XAUUSD ticks.

The adapter performs no trading and does not archive by itself. Callers must pass
its ProviderEvents through ApprovedSourceIngestionService so the exact supplier
grant and retention policy are checked before persistence.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from typing import Any, Callable, Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from app.data.approved_source_registry import ProviderEvent
from app.intelligence.cross_market import GoldMarketObservation, RightsStatus


class TickFeedAPIError(RuntimeError):
    """Sanitized TickFeed transport, HTTP or response error."""

    def __init__(self, message: str, *, status_code: int | None = None,
                 provider_code: str | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.provider_code = provider_code


@dataclass(frozen=True, slots=True)
class TickFeedTickPage:
    events: tuple[ProviderEvent, ...]
    truncated: bool
    next_start_time: str | None
    response_count: int


class TickFeedRESTAdapter:
    """Fetch XAUUSD tick history from TickFeed without side effects.

    TickFeed's historical tick endpoint is used rather than its live price
    endpoint: the former preserves the upstream historical bid/ask basis.
    The provider does not expose a unique event ID in each tick record, so this
    adapter deliberately leaves source_event_id unset and never deduplicates
    ticks merely because timestamps or prices match.
    """

    provider = "TickFeed"
    feed_id = "tickfeed-rest-ticks"
    instrument = "XAUUSD"
    market_type = "spot_otc"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        base_url: str = "https://api.tickfeed.pro",
        timeout: float = 15.0,
        rights_evidence_ref: str,
        rights_status: RightsStatus,
        opener: Callable[..., Any] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        key = api_key if api_key is not None else os.getenv("TICKFEED_API_KEY")
        if not isinstance(key, str) or not key.strip():
            raise ValueError("TICKFEED_API_KEY is required")
        if not isinstance(base_url, str) or not base_url.startswith("https://"):
            raise ValueError("base_url must use HTTPS")
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0:
            raise ValueError("timeout must be positive")
        if not isinstance(rights_evidence_ref, str) or not rights_evidence_ref.strip():
            raise ValueError("rights_evidence_ref is required")
        if rights_status not in ("research_approved", "commercial_approved"):
            raise ValueError("unsupported rights_status")
        self._api_key = key
        self.base_url = base_url.rstrip("/")
        self.timeout = float(timeout)
        self.rights_evidence_ref = rights_evidence_ref
        self.rights_status = rights_status
        self._opener = opener or urlopen
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    @staticmethod
    def _parse_time(value: Any, field: str) -> datetime:
        if not isinstance(value, str) or not value.strip():
            raise TickFeedAPIError(f"TickFeed response is missing {field}")
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise TickFeedAPIError(f"TickFeed returned an invalid {field}") from exc
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise TickFeedAPIError(f"TickFeed {field} must include a timezone")
        return parsed.astimezone(timezone.utc)

    @staticmethod
    def _iso(value: datetime) -> str:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("since must be timezone-aware")
        return value.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")

    def _get_json(self, path: str, params: Mapping[str, str]) -> tuple[dict[str, Any], bytes]:
        query = urlencode(params)
        url = f"{self.base_url}{path}" + (f"?{query}" if query else "")
        request = Request(
            url,
            headers={
                "X-API-Key": self._api_key,
                "Accept": "application/json",
                "User-Agent": "XAMI/0.1 TickFeed read-only adapter",
            },
            method="GET",
        )
        try:
            response = self._opener(request, timeout=self.timeout)
            with response:
                raw = response.read()
        except HTTPError as exc:
            # Preserve only a small allowlisted provider error code. Never emit
            # the response body, URL, headers, credentials or provider message.
            safe_codes = {
                "unauthorized", "insufficient_balance", "account_inactive",
                "two_factor_required", "ip_rate_limited", "unsupported_symbol",
                "invalid_parameters", "invalid_range", "rate_limited",
                "upstream_unavailable", "data_unavailable",
                "upstream_symbol_missing", "busy",
            }
            provider_code = None
            try:
                error_payload = json.loads(exc.read(8192))
                candidate = error_payload.get("error", {}).get("code")
                if isinstance(candidate, str) and candidate in safe_codes:
                    provider_code = candidate
            except (UnicodeDecodeError, json.JSONDecodeError, AttributeError, TypeError):
                pass
            suffix = f" ({provider_code})" if provider_code else ""
            raise TickFeedAPIError(
                f"TickFeed returned HTTP {exc.code}{suffix}",
                status_code=exc.code,
                provider_code=provider_code,
            ) from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise TickFeedAPIError(f"TickFeed request failed: {type(exc).__name__}") from exc
        try:
            payload = json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise TickFeedAPIError("TickFeed returned invalid JSON") from exc
        if not isinstance(payload, dict):
            raise TickFeedAPIError("TickFeed response must be a JSON object")
        return payload, raw

    def fetch_tick_page(
        self,
        *,
        since: datetime | None = None,
        end: datetime | None = None,
        limit: int = 10_000,
    ) -> TickFeedTickPage:
        """Fetch one bounded page; callers must follow next_start_time explicitly."""
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 10_000:
            raise ValueError("limit must be between 1 and 10000")
        params = {"limit": str(limit)}
        if since is not None:
            params["start_time"] = self._iso(since)
        if end is not None:
            params["end_time"] = self._iso(end)
        if since is not None and end is not None and end <= since:
            raise ValueError("end must be later than since")

        payload, raw = self._get_json(f"/v1/ticks/{self.instrument}", params)
        if payload.get("symbol") != self.instrument:
            raise TickFeedAPIError("TickFeed returned an unexpected instrument")
        ticks = payload.get("ticks")
        if not isinstance(ticks, list):
            raise TickFeedAPIError("TickFeed response is missing its ticks array")
        truncated = payload.get("truncated", False)
        if not isinstance(truncated, bool):
            raise TickFeedAPIError("TickFeed truncated flag must be boolean")
        next_start = payload.get("next_start_time")
        if truncated and (not isinstance(next_start, str) or not next_start.strip()):
            raise TickFeedAPIError("truncated TickFeed page is missing next_start_time")
        if not truncated and next_start is not None and not isinstance(next_start, str):
            raise TickFeedAPIError("TickFeed next_start_time is invalid")

        received_at = self._clock()
        if received_at.tzinfo is None or received_at.utcoffset() is None:
            raise ValueError("clock must return a timezone-aware datetime")
        received_at = received_at.astimezone(timezone.utc)

        events: list[ProviderEvent] = []
        previous_source_time: datetime | None = None
        for item in ticks:
            if not isinstance(item, dict):
                raise TickFeedAPIError("TickFeed tick entries must be JSON objects")
            source_time = self._parse_time(item.get("time"), "tick time")
            if previous_source_time is not None and source_time < previous_source_time:
                raise TickFeedAPIError("TickFeed ticks are not in chronological order")
            previous_source_time = source_time
            try:
                observation = GoldMarketObservation(
                    provider=self.provider,
                    feed_id=self.feed_id,
                    instrument=self.instrument,
                    market_type=self.market_type,
                    contract_month=None,
                    source_timestamp=source_time,
                    received_at=received_at,
                    bid=item["bid"],
                    ask=item["ask"],
                    currency="USD",
                    quote_unit="USD/troy_ounce",
                    rights_status=self.rights_status,
                    rights_evidence_ref=self.rights_evidence_ref,
                )
            except (KeyError, TypeError, ValueError) as exc:
                raise TickFeedAPIError("TickFeed tick contains invalid quote fields") from exc
            # Keep the exact original HTTP response bytes. No provider event ID
            # exists in this API response, so same-ms ticks remain distinct.
            events.append(ProviderEvent(
                observation=observation,
                payload=raw,
                content_type="application/json",
                source_event_id=None,
            ))

        count = payload.get("count", len(ticks))
        if isinstance(count, bool) or not isinstance(count, int) or count != len(ticks):
            raise TickFeedAPIError("TickFeed count does not match the returned ticks")
        return TickFeedTickPage(tuple(events), truncated, next_start, count)

    def fetch_events(self, *, since: datetime | None, limit: int) -> tuple[ProviderEvent, ...]:
        """Provider-adapter protocol: return one page; caller controls pagination."""
        return self.fetch_tick_page(since=since, limit=limit).events

    def fetch_live_quote(self) -> ProviderEvent:
        """Fetch one live-price snapshot as a separately identified feed event.

        This endpoint is distinct from historical ticks: it is a REST snapshot,
        may repeat the same source tick on successive polls, and must not be
        treated as a lossless tick stream or used as Exness execution pricing.
        """
        payload, raw = self._get_json(f"/v1/price/{self.instrument}", {})
        if payload.get("symbol") != self.instrument:
            raise TickFeedAPIError("TickFeed returned an unexpected live instrument")
        source_time = self._parse_time(payload.get("tick_time"), "live tick time")
        age = payload.get("age_seconds")
        if isinstance(age, bool) or not isinstance(age, (int, float)) or age < 0:
            raise TickFeedAPIError("TickFeed returned an invalid live quote age")
        try:
            observation = GoldMarketObservation(
                provider=self.provider,
                feed_id="tickfeed-rest-live-price",
                instrument=self.instrument,
                market_type=self.market_type,
                contract_month=None,
                source_timestamp=source_time,
                received_at=self._clock(),
                bid=payload["bid"],
                ask=payload["ask"],
                currency="USD",
                quote_unit="USD/troy_ounce",
                rights_status=self.rights_status,
                rights_evidence_ref=self.rights_evidence_ref,
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise TickFeedAPIError("TickFeed live quote contains invalid fields") from exc
        return ProviderEvent(
            observation=observation,
            payload=raw,
            content_type="application/json",
            source_event_id=None,
        )
