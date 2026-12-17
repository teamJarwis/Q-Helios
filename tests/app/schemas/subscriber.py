from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.base import RequestModel

from app.schemas.crash_test import FallTogetherRead
from app.schemas.plans import WhatIfResponse
from app.schemas.rule import RuleCheckResponse


class SubscriberCreate(RequestModel):
    name: str = Field(min_length=1, max_length=200, examples=["Asha"])
    note: str | None = None


class SubscriberUpdate(RequestModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    note: str | None = None


class SubscriptionCreate(RequestModel):
    strategy_id: int
    amount_usd: float = Field(gt=0, examples=[300])
    stop_loss_pct: float | None = Field(default=None, ge=5, le=95, description="Delta's stop-loss slider, 5–95%.")


class SubscriptionUpdate(RequestModel):
    amount_usd: float | None = Field(default=None, gt=0)
    stop_loss_pct: float | None = Field(default=None, ge=5, le=95)


class SubscriptionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    subscriber_id: int
    strategy_id: int
    strategy_name: str
    amount_usd: float
    stop_loss_pct: float | None
    created_at: datetime


class SubscriberRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    note: str | None
    created_at: datetime
    total_usd: float
    subscriptions: list[SubscriptionRead]


class SubscriberReport(BaseModel):

    subscriber: SubscriberRead
    fall_together: list[FallTogetherRead]
    fall_together_total: int
    worst_scenario_name: str | None
    worst_scenario_usd: float | None
    rules: RuleCheckResponse
    what_if: WhatIfResponse
    took_ms: float
