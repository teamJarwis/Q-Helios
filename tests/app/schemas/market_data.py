from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.base import RequestModel

Interval = Literal["1m", "5m", "15m", "1h", "4h", "1d"]


class CandleCreate(RequestModel):

    symbol: str = Field(min_length=1, max_length=100, examples=["BTCUSD"])
    observed_at: datetime = Field(examples=["2026-11-27T12:00:00Z"])
    interval: Interval = "1h"
    open: float | None = Field(default=None, gt=0, examples=[59400])
    high: float | None = Field(default=None, gt=0, examples=[59900])
    low: float | None = Field(default=None, gt=0, examples=[59200])
    close: float = Field(gt=0, examples=[59500])
    volume: float | None = Field(default=None, ge=0)
    implied_volatility: float | None = Field(
        default=None, ge=0, le=1000, description="Percent, e.g. 52.5", examples=[52.5]
    )
    source: str = Field(default="delta", max_length=50)

    @field_validator("symbol")
    @classmethod
    def tidy_symbol(cls, symbol: str) -> str:
        return symbol.strip().upper()

    @model_validator(mode="after")
    def check_prices(self):
        prices = [p for p in (self.open, self.close) if p is not None]
        if self.high is not None and self.low is not None and self.high < self.low:
            raise ValueError("high can't be below low")
        if self.high is not None and any(p > self.high for p in prices):
            raise ValueError("open and close can't be above high")
        if self.low is not None and any(p < self.low for p in prices):
            raise ValueError("open and close can't be below low")
        return self


class CandleBulkCreate(RequestModel):

    candles: list[CandleCreate] = Field(min_length=1, max_length=5000)


class BulkResult(BaseModel):
    received: int
    saved: int


class CandleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    symbol: str
    observed_at: datetime
    interval: str
    open: float | None
    high: float | None
    low: float | None
    close: float
    volume: float | None
    implied_volatility: float | None
    source: str
    created_at: datetime


class SymbolSummary(BaseModel):
    symbol: str
    interval: str
    candles: int
    first: datetime
    last: datetime
