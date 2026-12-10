from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class Tick(BaseModel):
    """A single provider-labelled XAUUSD bid/ask quote."""

    symbol: Literal["XAUUSD"]
    timestamp: datetime
    bid: float = Field(gt=0, allow_inf_nan=False)
    ask: float = Field(gt=0, allow_inf_nan=False)
    source: str = Field(default="unspecified", min_length=1, max_length=128)

    @field_validator("timestamp")
    @classmethod
    def timestamp_must_be_timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamp must include a timezone; UTC is preferred")
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def ask_must_not_be_below_bid(self):
        if self.ask < self.bid:
            raise ValueError("ask must be greater than or equal to bid")
        return self

    @property
    def mid(self) -> float:
        return (self.bid + self.ask) / 2.0

    @property
    def spread(self) -> float:
        return self.ask - self.bid


class MarketState(BaseModel):
    symbol: Literal["XAUUSD"] = "XAUUSD"
    observed_at: datetime
    mid: float
    spread: float
    spread_bps: float
    momentum_bps: float
    volatility_bps: float
    direction: Literal["UP", "DOWN", "FLAT", "UNKNOWN"]
    regime: Literal["CALM", "ACTIVE", "HIGH_VOLATILITY", "UNKNOWN"]
    ready: bool


class SignalDecision(BaseModel):
    symbol: Literal["XAUUSD"] = "XAUUSD"
    decision_at: datetime
    action: Literal["BUY", "SELL", "NO_TRADE"]
    reason: str
    confidence: float = Field(ge=0, le=1)
    paper_only: Literal[True] = True
