from pydantic import BaseModel, Field, model_validator

from app.schemas.base import RequestModel


class LeverageRequest(RequestModel):
    amount_usd: float = Field(default=1000, gt=0, le=10_000_000, examples=[1000])
    levels: list[float] = Field(default=[0.5, 1, 2, 3, 5, 10], min_length=1, max_length=12,
                                description="Leverage multiples to compare (1 = as the strategy trades). 0.1–100 each.")
    stop_loss_pct: float | None = Field(default=None, ge=5, le=95)
    days: int = Field(default=365, ge=30, le=730)
    horizon_hours: int = Field(default=24, ge=1, le=168)

    @model_validator(mode="after")
    def check_rules(self):
        if any(not 0.1 <= m <= 100 for m in self.levels):
            raise ValueError("Each leverage must be from 0.1× to 100×")
        if len(set(self.levels)) != len(self.levels):
            raise ValueError("Each leverage can appear only once")
        self.levels = sorted(self.levels)
        return self


class LeverageLevel(BaseModel):
    leverage: float
    var_99_pct: float
    var_99_usd: float
    es_99_pct: float = Field(description="Average loss on the worst 1 day in 100, % of the amount.")
    es_99_usd: float
    worst_day_pct: float
    worst_day_usd: float
    wipeout_days: int = Field(description="Real days in the period that would have taken the whole amount (no stop-loss).")
    wipeout_share_pct: float
    stop_days: int | None = Field(description="Real days that would have reached your stop-loss.")
    wipeout_move_pct: float | None = Field(
        description="How far its coin must move against it to take the whole amount (straight-line estimate).")
    past_return_30d_pct: float | None = Field(description="Its real past return per 30 days × this leverage. Not a forecast.")
    past_return_30d_usd: float | None
    past_trades_wiped: int | None = Field(
        description="Its real trades of the last 90 days that would have lost the whole amount at this size.")


class LeverageResponse(BaseModel):
    strategy_id: int
    strategy_name: str
    has_enough_data: bool
    amount_usd: float
    strategy_leverage: float | None = Field(description="The leverage the strategy itself uses on Delta (its 1×).")
    coin: str | None
    loss_per_1pct_move_pct: float | None = Field(description="% of the amount it gains or loses per 1% move of its coin, at 1×.")
    past_trades: int
    levels: list[LeverageLevel]
    days_used: int
    explanation: str
    took_ms: float
