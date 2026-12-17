from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.base import RequestModel

Metric = Literal["loss_pct", "near_miss_count"]
Action = Literal["alert", "stop_loss"]


def check_rule_rules(metric: str, threshold: float, scenario_id: int | None,
                     action: str, stop_loss_pct: float | None) -> None:
    if metric == "loss_pct" and scenario_id is None:
        raise ValueError("A loss rule needs scenario_id: the loss on which scenario?")
    if metric == "loss_pct" and threshold > 100:
        raise ValueError("A loss rule's threshold is a percent of the stake: at most 100")
    if metric == "near_miss_count" and threshold != int(threshold):
        raise ValueError("A near-miss rule's threshold is a whole number of near misses")
    if action == "stop_loss" and stop_loss_pct is None:
        raise ValueError("A stop_loss rule needs stop_loss_pct (5–95, like Delta's slider)")
    if action == "alert" and stop_loss_pct is not None:
        raise ValueError("Only stop_loss rules have a stop_loss_pct")


class RuleCreate(RequestModel):

    name: str = Field(min_length=1, max_length=200, examples=["Strangles: stop at 20% if a 10% fall costs 40%"])
    subscriber_id: int | None = Field(default=None, description="Whose rule. Empty = a general rule.")
    strategy_id: int | None = Field(default=None, description="Leave empty to check every strategy.")
    scenario_id: int | None = Field(default=None, description="Needed for loss rules. Empty = any scenario.")
    metric: Metric = Field(examples=["loss_pct"],
                           description="'loss_pct': fires when the loss is worse than threshold %. "
                                       "'near_miss_count': fires at threshold near misses or more.")
    threshold: float = Field(gt=0, examples=[40])
    action: Action = Field(default="alert", examples=["stop_loss"])
    stop_loss_pct: float | None = Field(default=None, ge=5, le=95, examples=[20])
    enabled: bool = True
    note: str | None = None

    @model_validator(mode="after")
    def check_rules(self):
        check_rule_rules(self.metric, self.threshold, self.scenario_id, self.action, self.stop_loss_pct)
        return self


class RuleUpdate(RequestModel):

    name: str | None = Field(default=None, min_length=1, max_length=200)
    subscriber_id: int | None = None
    strategy_id: int | None = None
    scenario_id: int | None = None
    metric: Metric | None = None
    threshold: float | None = Field(default=None, gt=0)
    action: Action | None = None
    stop_loss_pct: float | None = Field(default=None, ge=5, le=95)
    enabled: bool | None = None
    note: str | None = None


class RuleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    subscriber_id: int | None
    strategy_id: int | None
    scenario_id: int | None
    metric: Metric
    threshold: float
    action: Action
    stop_loss_pct: float | None
    enabled: bool
    note: str | None
    created_at: datetime


class RuleCheckRequest(RequestModel):
    rule_ids: list[int] | None = Field(default=None, description="Which rules. Empty = every enabled rule.")
    subscriber_id: int | None = Field(
        default=None, description="Only this subscriber's rules plus the general ones, "
                                  "checked on the strategies they hold.")


class RuleCheckRead(BaseModel):
    rule_id: int
    rule_name: str
    strategy_id: int
    strategy_name: str
    scenario_id: int
    scenario_name: str
    status: Literal["triggered", "ok", "no_number"]
    value: float | None
    loss_with_stop_pct: float | None
    message: str
    slider_pct: float | None = None


class RuleCheckResponse(BaseModel):
    checked: int
    triggered: int
    results: list[RuleCheckRead]
    not_tested: list[str]
