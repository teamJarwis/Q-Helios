from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.schemas.base import RequestModel


class AutopilotLink(RequestModel):
    subscriber_id: int
    strategy_id: int
    symbols: list[str] = Field(min_length=1, max_length=10, description="Delta contracts that came from this "
                                                                        "subscription (Delta can't tell which did).")


class AutopilotSettings(RequestModel):
    enabled: bool = False
    default_kind: Literal["max_loss_usd", "pct_from_entry", "swing_low"] = "max_loss_usd"
    default_value: float = Field(5, gt=0, le=1_000_000, description="$ per position, % from the entry price, or "
                                                                     "(swing_low) how many hours of chart to read.")
    trail_on_delta: bool = Field(False, description="Chart rule only: place Delta's own trailing stop, which Delta "
                                                    "moves 24/7 even with this computer off.")
    tp_style: Literal["none", "aggressive", "short_term", "balanced", "loss_cover"] = Field(
        "none", description="Take-profit style (the trader's choice, never advice): see app/integrations/take_profit.py.")
    links: list[AutopilotLink] = Field(default_factory=list, max_length=20)
    acknowledge: bool = Field(False, description="Must be true to switch it on: it then places stop orders on your "
                                                 "Delta demo account without asking each time.")

    @model_validator(mode="after")
    def check(self):
        if self.default_kind == "pct_from_entry" and not 0.1 <= self.default_value <= 50:
            raise ValueError("A stop % from the entry price must be between 0.1 and 50.")
        if self.default_kind == "swing_low" and not (3 <= self.default_value <= 168 and self.default_value == int(self.default_value)):
            raise ValueError("The chart rule reads 3 to 168 whole hours of the chart.")
        if self.enabled and not self.acknowledge:
            raise ValueError("To switch the autopilot on, tick that it may place stop orders on your demo account "
                             "without asking each time.")
        return self


class AutopilotLine(BaseModel):
    symbol: str
    source: Literal["fired rule", "default rule", "take-profit rule", "cleanup"]
    action: Literal["keep", "place", "replace", "cancel", "blocked", "skipped", "paused", "done", "failed"]
    text: str


class AutopilotCycle(BaseModel):
    at: str
    sent: bool = Field(description="false = dry run: nothing was sent.")
    lines: list[AutopilotLine]
    done: list[str]
    note: str


class AutopilotStatus(BaseModel):
    enabled: bool
    default_kind: str
    default_value: float
    trail_on_delta: bool = False
    tp_style: str = "none"
    links: list[dict]
    switched_off_reason: str | None
    changed_at: str | None
    keys_configured: bool
    loop_running: bool
    loop_note: str | None = None
    every_s: int
    actions_left_this_hour: int
    max_actions_per_hour: int
    last_run: str | None
    last_result: AutopilotCycle | None
    last_error: str | None = Field(None, description="Why the last cycle couldn't run (e.g. Delta down); None = it ran.")
    note: str
