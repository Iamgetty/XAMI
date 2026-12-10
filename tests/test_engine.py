from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api import app
from app.market_state import MarketStateEstimator
from app.models import Tick
from app.risk import RiskGate


def make_tick(ts, price=2000.0, spread=0.1):
    return Tick(
        symbol="XAUUSD", timestamp=ts,
        bid=price - spread / 2, ask=price + spread / 2,
    )


def test_tick_rejects_naive_timestamp():
    with pytest.raises(ValidationError):
        Tick(symbol="XAUUSD", timestamp=datetime(2026, 1, 1), bid=2000, ask=2000.1)


def test_tick_rejects_ask_below_bid():
    with pytest.raises(ValidationError):
        Tick(symbol="XAUUSD", timestamp=datetime.now(timezone.utc), bid=2001, ask=2000)


def test_tick_contract_is_xauusd_only():
    with pytest.raises(ValidationError):
        Tick(symbol="EURUSD", timestamp=datetime.now(timezone.utc), bid=1.1, ask=1.1001)


def test_market_state_warms_up_before_direction():
    estimator = MarketStateEstimator()
    now = datetime.now(timezone.utc)
    state = None
    for i in range(5):
        state = estimator.update(make_tick(now + timedelta(seconds=i), 2000 + i))
    assert state is not None
    assert state.direction == "UNKNOWN"
    assert state.ready is False


def test_market_state_rejects_out_of_order_ticks():
    estimator = MarketStateEstimator()
    now = datetime.now(timezone.utc)
    estimator.update(make_tick(now))
    with pytest.raises(ValueError, match="strictly increasing"):
        estimator.update(make_tick(now))


def test_risk_gate_rejects_unready_market():
    state = MarketStateEstimator().update(make_tick(datetime.now(timezone.utc)))
    decision = RiskGate().approve_candidate(state)
    assert decision.action == "NO_TRADE"
    assert decision.paper_only is True


def test_api_health_is_paper_only():
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["project"] == "XAMI"
    assert response.json()["mode"] == "paper_only"
