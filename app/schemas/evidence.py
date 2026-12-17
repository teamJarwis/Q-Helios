from datetime import datetime

from pydantic import BaseModel, Field


class HiddenWeeksRead(BaseModel):
    strategy_id: int
    strategy_name: str
    trades: int
    days: int
    looked_fine_days: int = Field(description="Days its last 7 days showed 0% or better.")
    hidden_bad_weeks: int = Field(description="Of those, days whose next 7 days lost 5% or more.")
    worst_next_week_pct: float | None
    worst_next_week_day: datetime | None


class TodayGap(BaseModel):
    strategy_id: int
    strategy_name: str
    returns_7d_pct: float | None = Field(description="What the Marketplace card shows now.")
    drawdown_pct: float | None
    worst_scenario_loss_pct: float | None = Field(description="Q-Helios: its worst tested day.")
    var_99_pct: float | None = Field(description="Q-Helios: lost at least this on the worst 1 day in 100.")
    total_subscribed_usd: float | None


class EvidenceReport(BaseModel):
    strategies: int
    strategies_with_hidden_bad_week: int
    looked_fine_days: int
    hidden_bad_weeks: int
    hidden_share_pct: float | None
    bad_week_pct: float
    per_strategy: list[HiddenWeeksRead]
    today: list[TodayGap]
    today_usd: float = Field(description="Subscriber money in strategies whose card shows 0% or better right now.")
    hidden_subscribers: int = Field(description="Today's subscribers of the strategies that had a hidden bad week.")
    hidden_usd: float = Field(description="Today's subscribed money in those strategies.")
    today_subscribers: int
    method: str


class BacktestRead(BaseModel):
    scored_days: int
    bad_weeks: int
    qh_warned_days: int
    qh_caught: int
    qh_bad_after_warning_pct: float | None
    qh_bad_without_warning_pct: float | None
    card_warned_days: int
    card_caught: int
    card_bad_after_warning_pct: float | None
    card_bad_without_warning_pct: float | None
    works: bool = Field(description="Pre-set test: a bad week is MORE likely after a Q-Helios warning than without one.")
    method: str
