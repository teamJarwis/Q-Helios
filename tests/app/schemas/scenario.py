from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.base import RequestModel

ScenarioKind = Literal["fixed", "historical", "sampled"]
MAX_MOVE_PCT = 1000


def clean_shocks(shocks: dict[str, float]) -> dict[str, float]:
    if not shocks:
        raise ValueError("shocks needs at least one asset, e.g. {\"BTC\": 10}")
    cleaned: dict[str, float] = {}
    for asset, move in shocks.items():
        name = asset.strip().upper()
        if not name or len(name) > 20 or not name.isalnum():
            raise ValueError(f"'{asset}' is not a valid asset name (letters and digits only, e.g. BTC)")
        if name in cleaned:
            raise ValueError(f"{name} appears more than once")
        if move <= -100:
            raise ValueError(f"{name}: a move of {move}% is impossible (must be above -100%)")
        if move > MAX_MOVE_PCT:
            raise ValueError(f"{name}: a move of {move}% is too big (at most +{MAX_MOVE_PCT}%)")
        cleaned[name] = float(move)
    return cleaned


def check_scenario_rules(kind: str, historical_date: date | None) -> None:
    if kind == "historical" and historical_date is None:
        raise ValueError("A historical scenario needs historical_date (the real day it copies)")
    if kind != "historical" and historical_date is not None:
        raise ValueError("Only historical scenarios have a historical_date")


class ScenarioCreate(RequestModel):

    name: str = Field(min_length=1, max_length=200, examples=["BTC +10% in a day"])
    description: str | None = Field(default=None, examples=["Bitcoin jumps 10% within 24 hours"])
    kind: ScenarioKind = Field(examples=["fixed"])
    shocks: dict[str, float] = Field(examples=[{"BTC": 10}])
    horizon_hours: int = Field(default=24, gt=0, le=24 * 365)
    historical_date: date | None = None

    @field_validator("shocks")
    @classmethod
    def validate_shocks(cls, shocks):
        return clean_shocks(shocks)

    @model_validator(mode="after")
    def check_rules(self):
        check_scenario_rules(self.kind, self.historical_date)
        return self


class ScenarioUpdate(RequestModel):

    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    kind: ScenarioKind | None = None
    shocks: dict[str, float] | None = None
    horizon_hours: int | None = Field(default=None, gt=0, le=24 * 365)
    historical_date: date | None = None

    @field_validator("shocks")
    @classmethod
    def validate_shocks(cls, shocks):
        return None if shocks is None else clean_shocks(shocks)


class ScenarioRead(BaseModel):

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None
    kind: ScenarioKind
    shocks: dict[str, float]
    horizon_hours: int
    historical_date: date | None
    created_at: datetime
