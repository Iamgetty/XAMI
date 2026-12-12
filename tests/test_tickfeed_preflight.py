import json
from io import BytesIO

import pytest

from app.data import tickfeed_preflight as preflight


class Headers(dict):
    def get(self, key, default=None):
        return super().get(key, default)


class FakeResponse(BytesIO):
    def __init__(self, payload, headers=None):
        super().__init__(json.dumps(payload).encode())
        self.headers = Headers(headers or {})

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def test_preflight_free_checks_only_and_does_not_reveal_key(monkeypatch):
    calls = []

    def fake_open(request, timeout):
        calls.append(request.full_url)
        if request.full_url.endswith("/v1/usage"):
            return FakeResponse({"balance": "12 USD"}, {"X-Balance": "12 USD"})
        return FakeResponse({"symbols": [{"symbol": "XAUUSD"}]})

    monkeypatch.setattr(preflight, "urlopen", fake_open)
    result = preflight.run_preflight(api_key="secret-test-key")
    assert result["status"] == "authenticated"
    assert result["xauusd_listed"] is True
    assert result["sample_tick_requested"] is False
    assert result["live_price_requested"] is False
    assert len(calls) == 2
    assert all("/v1/ticks/" not in url for url in calls)
    assert all("/v1/price/" not in url for url in calls)


def test_preflight_sample_tick_is_explicit(monkeypatch):
    calls = []

    def fake_open(request, timeout):
        calls.append(request.full_url)
        if request.full_url.endswith("/v1/usage"):
            return FakeResponse({"balance": "12 USD"})
        if request.full_url.endswith("/v1/symbols"):
            return FakeResponse({"symbols": [{"symbol": "XAUUSD"}]})
        return FakeResponse(
            {"symbol": "XAUUSD", "count": 1, "ticks": [{"time": "2026-12-11T12:00:00.001Z"}]},
            {"X-Request-Cost": "0.002 USD"},
        )

    monkeypatch.setattr(preflight, "urlopen", fake_open)
    result = preflight.run_preflight(api_key="secret-test-key", sample_tick=True)
    assert result["sample_tick_requested"] is True
    assert result["sample_tick_count"] == 1
    assert result["sample_request_cost_header"] == "0.002 USD"
    assert any("/v1/ticks/XAUUSD" in url for url in calls)


def test_preflight_live_price_is_explicit_and_validates_quote(monkeypatch):
    calls = []

    def fake_open(request, timeout):
        calls.append(request.full_url)
        if request.full_url.endswith("/v1/usage"):
            return FakeResponse({"balance": "12 USD"})
        if request.full_url.endswith("/v1/symbols"):
            return FakeResponse({"symbols": [{"symbol": "XAUUSD"}]})
        return FakeResponse({
            "symbol": "XAUUSD",
            "bid": 3718.89,
            "ask": 3719.04,
            "spread": 0.15,
            "tick_time": "2026-12-11T20:09:53.882000Z",
            "age_seconds": 0.558,
            "freshness": "fresh",
            "market_open": True,
            "source": "live",
        })

    monkeypatch.setattr(preflight, "urlopen", fake_open)
    result = preflight.run_preflight(api_key="secret-test-key", live_price=True)
    assert result["live_price_requested"] is True
    assert result["live_price"]["bid"] == 3718.89
    assert result["live_price"]["ask"] == 3719.04
    assert result["live_price"]["freshness"] == "fresh"
    assert any(url.endswith("/v1/price/XAUUSD") for url in calls)
    assert not any("/v1/ticks/" in url for url in calls)


def test_preflight_rejects_invalid_live_price_quote(monkeypatch):
    def fake_open(request, timeout):
        if request.full_url.endswith("/v1/usage"):
            return FakeResponse({"balance": "12 USD"})
        if request.full_url.endswith("/v1/symbols"):
            return FakeResponse({"symbols": [{"symbol": "XAUUSD"}]})
        return FakeResponse({
            "symbol": "XAUUSD", "bid": 3720.0, "ask": 3719.0,
            "tick_time": "2026-12-11T20:09:53Z", "age_seconds": 0.1,
        })

    monkeypatch.setattr(preflight, "urlopen", fake_open)
    with pytest.raises(preflight.TickFeedPreflightError, match="invalid live XAUUSD quote"):
        preflight.run_preflight(api_key="secret-test-key", live_price=True)


def test_preflight_requires_api_key():
    with pytest.raises(ValueError, match="TICKFEED_API_KEY"):
        preflight.run_preflight(api_key="")


def test_http_errors_are_sanitized(monkeypatch):
    from urllib.error import HTTPError

    def fail(*args, **kwargs):
        raise HTTPError("https://api.tickfeed.pro?secret", 401, "bad", {}, None)

    monkeypatch.setattr(preflight, "urlopen", fail)
    with pytest.raises(preflight.TickFeedPreflightError, match="HTTP 401") as exc:
        preflight.run_preflight(api_key="secret-test-key")
    assert "secret-test-key" not in str(exc.value)


def test_http_error_reports_allowlisted_provider_code_without_echoing_body(monkeypatch):
    from urllib.error import HTTPError

    def unauthorized(request, timeout):
        raise HTTPError(
            request.full_url, 401, "Unauthorized", {},
            BytesIO(b'{"error":{"code":"unauthorized","message":"secret=hidden"}}'),
        )

    monkeypatch.setattr(preflight, "urlopen", unauthorized)
    with pytest.raises(
        preflight.TickFeedPreflightError,
        match="HTTP 401 \\(unauthorized\\)",
    ) as caught:
        preflight.run_preflight(api_key="test-secret")

    assert caught.value.status_code == 401
    assert caught.value.provider_code == "unauthorized"
    assert "/v1/usage" in str(caught.value)
    assert "hidden" not in str(caught.value)
    assert "test-secret" not in str(caught.value)
