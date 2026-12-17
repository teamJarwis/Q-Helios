from datetime import datetime

from pydantic import BaseModel


class AccuracySummary(BaseModel):
    trades: int
    in_range_pct: float | None = None
    in_calibrated_pct: float | None = None
    calibrated_width_pts: float | None = None
    within_1pt_pct: float | None = None
    direction_right_pct: float | None = None
    median_error_pts: float | None = None
    minute_prices_pct: float | None = None


class StrategyAccuracy(AccuracySummary):
    strategy: str
    trades_checked: int


class AccuracyReport(BaseModel):
    available: bool
    checked_at: datetime | None = None
    target_pct: float
    slack_pts: float
    overall: AccuracySummary | None = None
    longer_trades: AccuracySummary | None = None
    strategies: list[StrategyAccuracy] = []
    explanation: str


class TradeAccuracy(BaseModel):
    strategy: str
    opened_at: datetime
    closed_at: datetime
    hours: float
    move_pct: float
    method: str
    prices: str
    predicted_roi_pct: float
    low_roi_pct: float
    high_roi_pct: float
    calibrated_low_pct: float | None
    calibrated_high_pct: float | None
    actual_roi_pct: float
    inside_range: bool
