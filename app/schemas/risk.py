from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.base import RequestModel

from app.schemas.crash_test import Holding


class RiskSettings(RequestModel):
    capital_usd: float = Field(default=1000, gt=0, description="The stake. Percentages are of this.")
    horizon_hours: int = Field(default=24, ge=1, le=168,
                               description="How long each real move lasts (24 = one day).")
    days: int = Field(default=365, ge=30, le=730, description="How far back to take real moves from.")
    trades_to_test: int = Field(default=10, ge=1, le=100)
    stop_loss_pct: float | None = Field(default=None, ge=5, le=95)
    use_position_model: bool = True
    volatility_pct: float | None = Field(default=None, gt=0, le=500)


class GreeksRead(BaseModel):
    asset: str
    spot: float
    delta_usd_per_1pct: float = Field(description="$ gained (+) or lost (−) if the coin rises 1%.")
    gamma_usd_per_1pct: float = Field(description="How much that delta changes after another 1% rise.")
    vega_usd_per_vol_point: float = Field(description="$ for 1 point more volatility (e.g. 50% → 51%).")
    theta_usd_per_day: float = Field(description="$ gained (+) or lost (−) per day as time passes.")


class StrategyRiskResponse(BaseModel):
    strategy_id: int
    strategy_name: str
    has_enough_data: bool
    capital_usd: float
    horizon_hours: int
    days_used: int
    period_start: datetime | None
    period_end: datetime | None
    var_95_pct: float | None
    var_99_pct: float | None
    es_95_pct: float | None
    es_99_pct: float | None
    worst_pct: float | None
    worst_day_end: datetime | None
    best_pct: float | None
    var_99_low_pct: float | None
    var_99_high_pct: float | None
    greeks: list[GreeksRead]
    explanation: str
    based_on: str | None
    took_ms: float
    engine_ms: float


class PortfolioRiskRequest(RiskSettings):
    holdings: list[Holding] = Field(min_length=1, max_length=50)


class ContributionRead(BaseModel):
    strategy_id: int
    strategy_name: str
    amount_usd: float
    var_99_usd: float
    es_99_contribution_usd: float
    share_of_es_pct: float | None


class PortfolioRiskResponse(BaseModel):
    has_enough_data: bool
    total_invested_usd: float
    horizon_hours: int
    days_used: int
    var_95_usd: float | None
    var_99_usd: float | None
    es_95_usd: float | None
    es_99_usd: float | None
    var_99_pct: float | None
    standalone_var_99_sum_usd: float | None
    diversification_benefit_pct: float | None = Field(
        description="How much smaller the portfolio's VaR 99 is than the strategies' own VaRs added up. "
                    "0% = they all have their bad days together."
    )
    contributions: list[ContributionRead]
    strategies_without_data: list[int]
    explanation: str
    took_ms: float
    engine_ms: float


class CrashLine(BaseModel):
    scenario_id: int
    scenario_name: str
    has_enough_data: bool
    loss_pct: float | None
    loss_low_pct: float | None
    loss_high_pct: float | None
    near_miss_count: int


class RiskCardRead(BaseModel):

    model_config = {"from_attributes": True}

    strategy_id: int
    strategy_name: str
    has_enough_data: bool
    model_side: str | None
    model_side_accuracy_pct: float | None
    var_95_pct: float | None
    var_99_pct: float | None
    es_95_pct: float | None
    es_99_pct: float | None
    worst_day_pct: float | None
    worst_day_end: datetime | None
    days_used: int
    greeks: list[GreeksRead]
    crash: list[CrashLine]
    worst_scenario_id: int | None
    worst_scenario_loss_pct: float | None
    subscribers: int | None
    total_subscribed_usd: float | None
    money_at_risk_99_usd: float | None
    summary: str
    engine_version: str
    calculated_at: datetime
