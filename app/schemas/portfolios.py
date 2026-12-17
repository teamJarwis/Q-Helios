from datetime import datetime

from pydantic import BaseModel, Field, model_validator

from app.schemas.base import RequestModel
from app.schemas.crash_test import PortfolioResponse
from app.schemas.plans import PlanHolding, WhatIfResponse
from app.schemas.risk import PortfolioRiskResponse


def check_portfolio_rules(holdings: list[PlanHolding] | None) -> None:
    if holdings is None:
        return
    ids = [h.strategy_id for h in holdings]
    if len(set(ids)) != len(ids):
        raise ValueError("Each strategy can appear only once in a portfolio: change its amount instead")


class PortfolioCreate(RequestModel):
    name: str = Field(min_length=1, max_length=200, examples=["My BTC mix"])
    note: str | None = None
    holdings: list[PlanHolding] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def check_rules(self):
        check_portfolio_rules(self.holdings)
        return self


class PortfolioUpdate(RequestModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    note: str | None = None
    holdings: list[PlanHolding] | None = Field(
        default=None, min_length=1, max_length=50, description="If sent, replaces every holding.")

    @model_validator(mode="after")
    def check_rules(self):
        check_portfolio_rules(self.holdings)
        return self


class PortfolioHoldingRead(BaseModel):
    strategy_id: int
    strategy_name: str
    amount_usd: float
    stop_loss_pct: float | None


class PortfolioRead(BaseModel):
    id: int
    name: str
    note: str | None
    total_usd: float
    holdings: list[PortfolioHoldingRead]
    created_at: datetime
    updated_at: datetime


class PastReturn(BaseModel):
    strategy_id: int
    strategy_name: str
    past_return_30d_pct: float | None = Field(
        description="Its real published trade results over the last 90 days ÷ 3, % of stake. Not a forecast.")
    trades: int


class PortfolioAnalysis(BaseModel):

    portfolio: PortfolioRead
    crash: PortfolioResponse
    risk: PortfolioRiskResponse
    what_if: WhatIfResponse
    past_returns: list[PastReturn]
    past_return_30d_usd: float | None = Field(
        description="What these amounts would have earned per 30 days, from the strategies' real past results.")
    took_ms: float


class BuilderRequest(RequestModel):
    budget_usd: float = Field(default=1000, gt=0, le=10_000_000, examples=[1000])
    strategy_ids: list[int] | None = Field(
        default=None, max_length=50, description="Which strategies it may use. Empty = all of them.")
    max_share_pct: float = Field(default=50, gt=0, le=100,
                                 description="Never more than this % of the budget in one strategy.")
    max_loss_99_usd: float | None = Field(
        default=None, gt=0, description="Your limit: the most you accept losing on average on the worst 1 day "
                                        "in 100 (ES 99%), in dollars. Optional.")
    stop_loss_pct: float | None = Field(default=None, ge=5, le=95, description="The same stop-loss on every strategy.")
    points: int = Field(default=8, ge=3, le=15, description="How many points on the curve to try.")
    days: int = Field(default=365, ge=30, le=730)
    horizon_hours: int = Field(default=24, ge=1, le=168)

    @model_validator(mode="after")
    def check_rules(self):
        if self.strategy_ids is not None and len(set(self.strategy_ids)) != len(self.strategy_ids):
            raise ValueError("Each strategy can appear only once")
        return self


class BuilderPoint(BaseModel):
    label: str
    holdings: list[PortfolioHoldingRead]
    var_99_usd: float
    es_99_usd: float = Field(description="Average loss on the worst 1 day in 100 (negative = loss).")
    past_return_30d_usd: float = Field(description="What this mix would have earned per 30 days. Not a forecast.")
    past_return_30d_pct: float
    within_limit: bool | None = Field(description="Inside your max_loss_99_usd (None when you gave no limit).")
    notes: list[str]


class BuilderResponse(BaseModel):
    has_enough_data: bool
    budget_usd: float
    points: list[BuilderPoint] = Field(description="Lowest risk first; each one earned more in the past than the one before.")
    best_within_limit: BuilderPoint | None = Field(
        description="The mix with the highest past return inside your limit (only when you gave one and a mix fits).")
    strategies_used: list[PastReturn]
    left_out: dict[int, str] = Field(description="Strategies it couldn't use, and why.")
    days_used: int
    explanation: str
    took_ms: float
