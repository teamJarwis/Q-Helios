from pydantic import BaseModel, Field

from app.schemas.base import RequestModel

from app.schemas.risk import RiskSettings


class PlanHolding(RequestModel):
    strategy_id: int
    amount_usd: float = Field(gt=0, examples=[300])
    stop_loss_pct: float | None = Field(default=None, ge=5, le=95)


class WhatIfRequest(RiskSettings):
    holdings: list[PlanHolding] = Field(min_length=1, max_length=50)
    max_share_pct: float = Field(default=50, gt=0, le=100,
                                 description="Mixes never put more than this % of the money in one strategy.")
    include_other_strategies: bool = Field(default=True,
                                           description="Also try mixes that use strategies not held now.")


class PlanAmount(BaseModel):
    strategy_id: int
    strategy_name: str
    amount_usd: float
    stop_loss_pct: float | None


class PlanRead(BaseModel):
    kind: str
    title: str
    holdings: list[PlanAmount]
    var_99_usd: float
    es_99_usd: float
    es_99_change_usd: float = Field(description="Against the current portfolio: + means a smaller loss.")
    past_trade_roi_pct: float | None = Field(
        description="The strategies' real average result per trade on Delta (last 30 trades), weighted by "
                    "amount: what the plan's mix has earned per trade in the past. Not a forecast.")
    notes: list[str]


class WhatIfResponse(BaseModel):
    has_enough_data: bool
    days_used: int
    horizon_hours: int
    plans: list[PlanRead]
    strategies_without_data: list[int]
    explanation: str
    took_ms: float
