from dataclasses import asdict
from threading import RLock

from fastapi import FastAPI, HTTPException

from .config import settings
from .intelligence.decision_engine import IntegratedDecisionEngine
from .market_state import MarketStateEstimator
from .models import MarketState, SignalDecision, Tick
from .paper import PaperBroker
from .risk import RiskGate

app = FastAPI(
    title="XAMI — XAUUSD Autonomous Market Intelligence",
    version="0.1.0",
    description="XAUUSD-only research API. Paper decisions only; no broker execution.",
)

estimator = MarketStateEstimator()
risk_gate = RiskGate()
paper_broker = PaperBroker()
latest_state: MarketState | None = None
latest_decision: SignalDecision | None = None
intelligence_engines: dict[str, IntegratedDecisionEngine] = {}
intelligence_lock = RLock()
latest_intelligence: dict | None = None


@app.get("/health")
def health():
    return {"status": "ok", "project": "XAMI", "symbol": "XAUUSD", "mode": "paper_only"}


@app.post("/v1/market/tick", response_model=MarketState)
def ingest_tick(tick: Tick):
    global latest_state, latest_decision
    if tick.symbol != settings.allowed_symbol:
        raise HTTPException(status_code=400, detail="Only XAUUSD is supported.")
    try:
        latest_state = estimator.update(tick)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    latest_decision = risk_gate.approve_candidate(latest_state)
    paper_broker.record_decision(latest_decision, tick)
    return latest_state



@app.post("/v1/intelligence/tick")
def ingest_intelligence_tick(tick: Tick):
    """Feed one chronological quote to the integrated paper-only intelligence."""
    global latest_intelligence
    if tick.symbol != settings.allowed_symbol:
        raise HTTPException(status_code=400, detail="Only XAUUSD is supported.")
    with intelligence_lock:
        engine = intelligence_engines.get(tick.source)
        if engine is None:
            engine = IntegratedDecisionEngine()
            intelligence_engines[tick.source] = engine
        try:
            decision = engine.update(tick)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        latest_intelligence = asdict(decision)
        return latest_intelligence


@app.get("/v1/intelligence/latest")
def get_latest_intelligence():
    with intelligence_lock:
        return latest_intelligence


@app.get("/v1/market/state", response_model=MarketState | None)
def get_market_state():
    return latest_state


@app.get("/v1/signals/latest", response_model=SignalDecision | None)
def get_latest_signal():
    return latest_decision


@app.get("/v1/paper/events")
def get_paper_events():
    return {"events": paper_broker.events[-100:]}
