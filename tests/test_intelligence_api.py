from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.api import app


client = TestClient(app)


def payload(i, price, source="api-test-feed"):
    return {
        "symbol": "XAUUSD",
        "timestamp": (datetime(2026, 2, 1, tzinfo=timezone.utc)
                      + timedelta(seconds=i)).isoformat(),
        "bid": price,
        "ask": price + 0.1,
        "source": source,
    }


def test_intelligence_api_warms_up_and_emits_paper_decision():
    source = "api-integration-feed"
    first = client.post("/v1/intelligence/tick", json=payload(0, 2000, source))
    assert first.status_code == 200
    assert first.json()["action"] == "NO_TRADE"
    result = None
    for i in range(1, 63):
        response = client.post(
            "/v1/intelligence/tick",
            json=payload(i, 2000 + i * 0.2, source),
        )
        assert response.status_code == 200
        result = response.json()
    assert result["action"] == "BUY"
    assert result["paper_only"] is True
    assert client.get("/v1/intelligence/latest").json()["source"] == source


def test_intelligence_api_rejects_out_of_order_quote():
    source = "api-order-feed"
    assert client.post("/v1/intelligence/tick", json=payload(2, 2000, source)).status_code == 200
    response = client.post("/v1/intelligence/tick", json=payload(1, 2001, source))
    assert response.status_code == 422
