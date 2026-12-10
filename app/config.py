from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    allowed_symbol: str = "XAUUSD"
    min_ticks_for_analysis: int = 20
    momentum_window: int = 12
    volatility_window: int = 20
    min_momentum_bps: float = 1.5
    max_spread_bps: float = 8.0
    high_volatility_bps: float = 3.0
    active_volatility_bps: float = 0.8
    paper_mode: bool = True


settings = Settings()
