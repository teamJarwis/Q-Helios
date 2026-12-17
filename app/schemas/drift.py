from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Status = Literal["normal", "watch", "changed", "no number"]


class ResultsRead(BaseModel):
    has_enough_data: bool
    status: Status
    recent_trades: int
    baseline_trades: int
    recent_from: datetime | None
    recent_avg_pct: float | None = Field(description="Average result of its recent trades, % of stake (Delta's ROI).")
    baseline_avg_pct: float | None
    recent_win_pct: float | None
    baseline_win_pct: float | None
    p_value: float | None = Field(description="Chance of a drop at least this big if nothing had changed "
                                              "(one-sided Mann–Whitney test).")
    slide_started_at: datetime | None = Field(description="CUSUM: the recent trade where the slide began.")
    text: str


class BehaviourRead(BaseModel):
    what: str
    unit: str
    recent: float
    before: float
    p_value: float
    changed: bool
    counts: bool = Field(description="False = shown for information only (size follows the money subscribed).")
    text: str


class NeighbourRead(BaseModel):
    opened_at: datetime
    roi_pct: float
    vol_24h: float
    ret_24h: float
    ret_7d: float
    distance: float


class ConditionsRead(BaseModel):
    has_enough_data: bool
    status: Status
    as_of: datetime | None
    vol_24h_now: float | None = Field(description="Typical hourly move over the last 24 h, % (std of hourly log moves).")
    ret_24h_now: float | None
    ret_7d_now: float | None
    vol_percentile: float | None = Field(description="Today's volatility vs the markets it opened trades in (0–100).")
    similar_trades: list[NeighbourRead]
    similar_loss_pct: float | None
    usual_loss_pct: float | None
    model_usable: bool = Field(description="True only if the similar-markets guess beat its usual loss rate "
                                           "on its newer trades (fair test).")
    tested_on: int
    knn_brier: float | None
    usual_brier: float | None
    text: str


class AlarmHistoryRead(BaseModel):
    points: int = Field(description="Points in its past where the alarm was replayed.")
    alarms: int
    next_avg_when_alarm: float | None = Field(description="Average result of the next 5 trades after an alarm, %.")
    next_avg_otherwise: float | None
    next_loss_pct_when_alarm: float | None = Field(description="% of alarms after which the next 5 trades lost overall.")
    next_loss_pct_otherwise: float | None
    luck_p: float | None = Field(None, description="Luck test: share of random slides of the alarm dates (runs kept "
                                                   "whole) with a gap at least as big. Below 0.05 = unlikely to be luck.")
    text: str


class TradePoint(BaseModel):
    opened_at: datetime
    roi_pct: float


class DriftResponse(BaseModel):
    strategy_id: int
    strategy_name: str
    coin: str
    status: Status
    headline: str
    results: ResultsRead
    behaviour: list[BehaviourRead]
    conditions: ConditionsRead
    alarm_history: AlarmHistoryRead
    trades: list[TradePoint] = Field(description="Every finished trade's result, oldest first (for the chart).")
    recent_trades: int
    explanation: str
    took_ms: float


class DriftSummaryRow(BaseModel):
    strategy_id: int
    strategy_name: str
    coin: str
    status: Status
    headline: str
    recent_avg_pct: float | None
    baseline_avg_pct: float | None
    p_value: float | None


class DriftSummary(BaseModel):
    strategies: list[DriftSummaryRow]
    counts: dict[str, int]
    alarm_history: AlarmHistoryRead = Field(description="The results alarm replayed through every strategy's past.")
    explanation: str
    took_ms: float
