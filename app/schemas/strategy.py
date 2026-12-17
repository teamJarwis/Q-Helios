from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.base import RequestModel

InstrumentType = Literal["options", "futures"]


class StrategyBase(RequestModel):

    name: str = Field(min_length=1, max_length=200, examples=["BTC Consistent Strangles"])
    provider: str = Field(min_length=1, max_length=200, examples=["Analytical Trader"])
    underlying: str = Field(min_length=1, max_length=20, examples=["BTC"])
    instrument_type: InstrumentType = Field(examples=["options"])
    style: str | None = Field(default=None, max_length=50, examples=["strangle"])
    leverage: Decimal | None = Field(default=None, gt=0, examples=[15])
    tags: list[str] = Field(default_factory=list, examples=[["Options", "Strangle"]])

    subscribers: int | None = Field(default=None, ge=0, examples=[692])
    total_subscribed_usd: Decimal | None = Field(default=None, ge=0, examples=[160681.24])
    returns_7d_pct: Decimal | None = Field(default=None, examples=[8.7])
    drawdown_pct: Decimal | None = Field(default=None, ge=0, examples=[0])
    worst_trade_pct: Decimal | None = Field(default=None, examples=[-6.5])


class StrategyCreate(StrategyBase):
    pass


class StrategyUpdate(RequestModel):

    name: str | None = Field(default=None, min_length=1, max_length=200)
    provider: str | None = Field(default=None, min_length=1, max_length=200)
    underlying: str | None = Field(default=None, min_length=1, max_length=20)
    instrument_type: InstrumentType | None = None
    style: str | None = Field(default=None, max_length=50)
    leverage: Decimal | None = Field(default=None, gt=0)
    tags: list[str] | None = None

    subscribers: int | None = Field(default=None, ge=0)
    total_subscribed_usd: Decimal | None = Field(default=None, ge=0)
    returns_7d_pct: Decimal | None = None
    drawdown_pct: Decimal | None = Field(default=None, ge=0)
    worst_trade_pct: Decimal | None = None


class StrategyRead(BaseModel):

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    provider: str
    underlying: str
    instrument_type: InstrumentType
    style: str | None
    leverage: float | None
    tags: list[str]

    subscribers: int | None
    total_subscribed_usd: float | None
    returns_7d_pct: float | None
    drawdown_pct: float | None
    worst_trade_pct: float | None

    model_side: str | None = None
    model_side_accuracy_pct: float | None = None
    model_side_at: datetime | None = None
    model_size_lots: float | None = None
    model_size_method: str | None = None
    model_size_error_pct: float | None = None
    model_size_at: datetime | None = None

    created_at: datetime
    updated_at: datetime
