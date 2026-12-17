from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.base import RequestModel

Method = Literal["expiry", "horizon"]


class CrashTestSettings(RequestModel):

    scenario_ids: list[int] | None = Field(
        default=None, description="Which scenarios to run. Leave empty to run all of them."
    )
    method: Method = Field(
        default="expiry",
        description="'expiry': positions held to expiry (as on the slides). "
                    "'horizon': repriced right after the move, keeping time value.",
    )
    capital_usd: float = Field(
        default=1000, gt=0,
        description="The stake the strategy's positions correspond to. Losses are a percent of this.",
    )
    volatility_pct: float | None = Field(
        default=None, gt=0, le=500,
        description="Override volatility (percent a year). Default: latest from market data, else 50.",
    )
    near_miss_window_days: int = Field(default=30, ge=1, le=3650)
    trades_to_test: int = Field(
        default=10, ge=1, le=100,
        description="When the strategy has no open positions: how many of its latest trades to test. "
                    "The result is the median trade (its usual position); the range covers them all.",
    )
    stop_loss_pct: float | None = Field(
        default=None, ge=5, le=95,
        description="The trader's stop-loss, as on Delta's slider (5–95%). Losses stop there. "
                    "Without one, losses stop at 100%: a subscription can't lose more than its stake.",
    )
    use_position_model: bool = Field(
        default=True,
        description="Futures strategies the position model can guess: test only the side (long or short) "
                    "it expects next. Only used where the model beat the simple guesses.",
    )


class CrashTestRequest(CrashTestSettings):

    spot: float | None = Field(
        default=None, gt=0, description="Override the reference price of the strategy's asset."
    )
    save: bool = Field(default=True, description="Store the results in crash_test_results.")


class NearMissRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    at: datetime
    move_pct: float


class ScenarioOutcomeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    scenario_id: int
    scenario_name: str
    has_enough_data: bool
    loss_pct: float | None
    loss_low_pct: float | None
    loss_high_pct: float | None
    pnl_usd: float | None
    near_miss_count: int
    near_miss_window_days: int
    near_misses: list[NearMissRead]
    explanation: str
    based_on: str | None
    result_id: int | None = None


class CrashTestResponse(BaseModel):
    strategy_id: int
    strategy_name: str
    method: Method
    capital_usd: float
    engine_version: str
    results: list[ScenarioOutcomeRead]
    took_ms: float
    engine_ms: float


class CrashTestResultRead(BaseModel):

    model_config = ConfigDict(from_attributes=True)

    id: int
    strategy_id: int
    scenario_id: int
    loss_pct: float | None
    loss_low_pct: float | None
    loss_high_pct: float | None
    near_miss_count: int
    near_miss_window_days: int | None
    has_enough_data: bool
    explanation: str | None
    based_on: str | None
    engine_version: str
    calculated_at: datetime



class Holding(RequestModel):
    strategy_id: int
    amount_usd: float = Field(gt=0, examples=[300])


class PortfolioRequest(CrashTestSettings):

    holdings: list[Holding] = Field(min_length=1, max_length=50)
    candidate: Holding | None = Field(
        default=None, description="A strategy the trader is thinking of adding."
    )
    threshold_pct: float = Field(
        default=20, gt=0, le=100,
        description="Two strategies 'fall together' if both lose at least this much in the same scenario.",
    )
    max_pairs: int = Field(
        default=5, ge=1, le=100,
        description="List only this many fall-together pairs, the costliest first "
                    "(fall_together_total says how many there are in all).",
    )


class ScenarioPortfolioRead(BaseModel):
    scenario_id: int
    scenario_name: str
    pnl_usd: float
    pnl_pct: float
    by_strategy_usd: dict[int, float]


class FallTogetherRead(BaseModel):
    strategy_a: int
    strategy_b: int
    scenario_ids: list[int]
    message: str
    together_usd: float


class PortfolioResponse(BaseModel):
    total_invested_usd: float
    scenarios: list[ScenarioPortfolioRead]
    worst_scenario_id: int | None
    worst_pnl_usd: float | None
    strategy_worst_pct: dict[int, float]
    diversification_ratio: float | None = Field(
        description="Portfolio's worst day ÷ sum of each strategy's own worst day. "
                    "1.0 = they all fail together; lower = they fail on different days."
    )
    loss_correlation: list[list[float]] | None
    strategy_order: list[int]
    fall_together: list[FallTogetherRead]
    fall_together_total: int
    candidate_warning: str | None
    worst_without_candidate_usd: float | None
    strategies_without_data: list[int]
    took_ms: float
    engine_ms: float
