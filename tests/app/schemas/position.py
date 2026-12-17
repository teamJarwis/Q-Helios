from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.base import RequestModel

ContractType = Literal["call", "put", "future"]
Side = Literal["long", "short"]
PositionSource = Literal["published", "model_estimate"]


def check_position_rules(
    contract_type: str,
    strike: Decimal | float | None,
    opened_at: datetime | None,
    closed_at: datetime | None,
) -> None:
    if contract_type in ("call", "put") and strike is None:
        raise ValueError("Options (call or put) need a strike price")
    if contract_type == "future" and strike is not None:
        raise ValueError("Futures don't have a strike price; leave strike empty")
    if opened_at and closed_at and closed_at < opened_at:
        raise ValueError("closed_at can't be before opened_at")


class PositionCreate(RequestModel):

    symbol: str = Field(min_length=1, max_length=100, examples=["C-BTC-60400-281126"])
    underlying: str = Field(min_length=1, max_length=20, examples=["BTC"])
    contract_type: ContractType = Field(examples=["call"])
    side: Side = Field(examples=["short"])
    strike: Decimal | None = Field(default=None, gt=0, examples=[60400])
    expiry: datetime | None = Field(default=None, examples=["2026-11-28T12:00:00Z"])
    quantity_lots: Decimal = Field(gt=0, examples=[125])
    entry_price: Decimal | None = Field(default=None, ge=0, examples=[310.5])
    opened_at: datetime | None = Field(default=None, examples=["2026-11-27T12:00:00Z"])
    closed_at: datetime | None = None
    pnl_pct: Decimal | None = Field(default=None, examples=[1.2])
    source: PositionSource = "published"

    @model_validator(mode="after")
    def check_rules(self):
        check_position_rules(self.contract_type, self.strike, self.opened_at, self.closed_at)
        return self


class PositionUpdate(RequestModel):

    symbol: str | None = Field(default=None, min_length=1, max_length=100)
    underlying: str | None = Field(default=None, min_length=1, max_length=20)
    contract_type: ContractType | None = None
    side: Side | None = None
    strike: Decimal | None = Field(default=None, gt=0)
    expiry: datetime | None = None
    quantity_lots: Decimal | None = Field(default=None, gt=0)
    entry_price: Decimal | None = Field(default=None, ge=0)
    opened_at: datetime | None = None
    closed_at: datetime | None = None
    pnl_pct: Decimal | None = None
    source: PositionSource | None = None


class PositionRead(BaseModel):

    model_config = ConfigDict(from_attributes=True)

    id: int
    strategy_id: int
    symbol: str
    underlying: str
    contract_type: ContractType
    side: Side
    strike: float | None
    expiry: datetime | None
    quantity_lots: float
    entry_price: float | None
    opened_at: datetime | None
    closed_at: datetime | None
    pnl_pct: float | None
    source: PositionSource
    created_at: datetime
