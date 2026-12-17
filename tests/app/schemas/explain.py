from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class ExplainStatus(BaseModel):
    running: bool = Field(description="Is the local model server (Ollama) answering?")
    has_model: bool = Field(description="Does it have the model Q-Helios asks for?")
    model: str


class ExplainSentence(BaseModel):
    text: str
    source: Literal["local AI", "rules"]
    fixed: bool = Field(False, description="A label or verdict shown exactly as Q-Helios wrote it (never reworded).")


class ExplainResponse(BaseModel):
    strategy_id: int
    strategy_name: str
    text: str = Field(description="The explanation shown to the trader.")
    sentences: list[ExplainSentence] = Field(description="One per fact, in order, with who wrote it.")
    source: Literal["local AI", "local AI + rules", "rules"] = Field(
        description="'local AI' = every sentence written by the local model and passed the checks; "
                    "'rules' = the facts themselves (model not running, or every sentence failed).")
    model: str | None
    facts: list[str] = Field(description="Everything the model was given. Every number in `text` comes from here.")
    checks: list[str] = Field(description="What the model's text was checked for before it could be shown.")
    problems: list[str] = Field(description="Sentences of the model that were not used, and why.")
    attempts: int
    note: str
    took_ms: float


class TradeSummary(BaseModel):
    index: int = Field(description="0 = newest finished trade.")
    opened_at: datetime
    closed_at: datetime
    hours: float
    roi_pct: float = Field(description="Delta's published result, % of the money put in.")
    legs_text: str
    move_pct: float | None = Field(description="The coin's real move while it was open, %.")
    engine_pct: float | None = Field(description="Q-Helios' re-run of the trade with that move, %.")
    engine_low_pct: float | None
    engine_high_pct: float | None
    explained: Literal["yes", "mostly", "no", "not re-run"] = Field(
        description="Does the price move explain Delta's result? Decided by rules from the numbers, never by AI.")
    verdict: str


class TradeList(BaseModel):
    strategy_id: int
    strategy_name: str
    trades: list[TradeSummary]
    counts: dict[str, int]
    note: str


class TradeExplainResponse(ExplainResponse):
    trade: TradeSummary


class RiskModelRead(BaseModel):
    available: bool
    reason: str | None = None
    train_points: int | None = None
    test_points: int | None = None
    test_from: datetime | None = None
    model_brier: float | None = None
    baseline_brier: float | None = None
    model_auc: float | None = None
    baseline_auc: float | None = None
    usable: bool = False
    alarms: int | None = None
    next_avg_when_alarm: float | None = None
    next_avg_otherwise: float | None = None
    lost_pct_when_alarm: float | None = None
    lost_pct_otherwise: float | None = None
    luck_p: float | None = None
    importance: dict[str, float] = {}
    note: str
