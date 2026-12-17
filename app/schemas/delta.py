from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.base import RequestModel


class DeltaStatus(BaseModel):
    configured: bool = Field(description="True when this request carries a Delta demo key, or the owner's own key is in use on this computer.")
    account: Literal["demo"] = "demo"
    note: str


class DeltaPositionRead(BaseModel):
    product_id: int
    symbol: str
    size: float = Field(description="Contracts: + long, − short.")
    entry_price: float
    liquidation_price: float | None


class StopLossRequest(RequestModel):
    subscriber_id: int = Field(gt=0)
    strategy_id: int = Field(gt=0)
    symbols: list[str] = Field(min_length=1, max_length=10,
                               description="Your Delta positions that came from this subscription (Delta can't tell).")


class StopLossSend(StopLossRequest):
    confirm_token: str = Field(min_length=8, max_length=128,
                               description="The code from the preview you checked.")


class StopOrderRead(BaseModel):
    symbol: str
    side: str
    size: int
    stop_price: float
    allowed_loss_usd: float
    mark_price: float | None
    distance_pct: float | None = Field(description="How far the price must still move to reach the stop, %.")
    distance: Literal["ok", "near", "passed"] | None
    liquidation_price: float | None
    beyond_liquidation: bool
    action: Literal["keep", "replace", "place"]
    cancels: list[str] = Field(description="Ids of older stops on this position that would be cancelled.")
    text: str


class StopLossPlan(BaseModel):
    subscriber_id: int
    strategy_id: int
    strategy_name: str
    rule_message: str
    slider_pct: float
    amount_usd: float
    max_loss_usd: float
    orders: list[StopOrderRead]
    can_send: bool
    nothing_to_send: bool
    blockers: list[str] = Field(description="Why it can't be sent, in plain words (empty = it can).")
    confirm_token: str | None = Field(description="Send this back to /send to place exactly these orders.")
    account: Literal["demo", "live"] = "demo"
    explanation: str


class StopLossSent(BaseModel):
    done: list[str]
    plan: StopLossPlan


LIVE_PHRASE = "PLACE REAL ORDERS"


class LiveStopLossSend(StopLossSend):
    typed_confirmation: str = Field(description=f"Must be exactly '{LIVE_PHRASE}': real money, typed by the trader.")


class LiveStatus(BaseModel):
    allowed: bool
    reasons: list[str] = Field(description="What is still missing before real-account stops can be used.")
    note: str


class AccountLeg(BaseModel):
    symbol: str
    coin: str
    kind: str
    side: str
    lots: float


class AccountScenario(BaseModel):
    scenario_name: str
    pnl_usd: float | None
    has_enough_data: bool


class AccountRisk(BaseModel):
    account: Literal["demo", "live"]
    legs: list[AccountLeg]
    skipped: list[str]
    worst: AccountScenario | None
    scenarios: list[AccountScenario]
    note: str
    stops: list[str] = Field(default_factory=list, description="Open stop orders counted: each stopped position's "
                                                               "loss ends at its stop price.")



class HedgeRequest(RequestModel):
    max_loss_usd: float = Field(gt=0, le=10_000_000, description="The most you can lose on a bad day ($): a hedge is "
                                                                 "prepared only when the crash test says it's beyond this.")
    protect_pct: float = Field(5, ge=1, le=20, description="How far from today's price the options start protecting (%).")


class HedgeSend(HedgeRequest):
    confirm_token: str = Field(min_length=8, max_length=128)


class HedgeOrderRead(BaseModel):
    coin: str
    position: str = Field(description="The futures position being hedged, e.g. 'long 1 lot'.")
    symbol: str | None = Field(description="The option to buy (None = no suitable option).")
    lots: int
    limit_price: float | None = Field(description="Its ask price now: the order is filled at once at this price or cancelled.")
    cost_usd: float | None
    reason: str


class HedgePlan(BaseModel):
    decision: Literal["no_positions", "inside_limit", "hedge", "no_option"]
    max_loss_usd: float
    worst_before_usd: float | None
    worst_before_scenario: str | None
    worst_after_usd: float | None = Field(description="Worst scenario with the options added (they are counted at what they cost).")
    worst_after_scenario: str | None
    cost_usd: float | None
    orders: list[HedgeOrderRead]
    can_send: bool
    blockers: list[str]
    confirm_token: str | None
    explanation: str


class StopHealthLine(BaseModel):
    symbol: str
    kind: Literal["stop", "no_stop", "orphan"]
    status: Literal["ok", "near", "passed", "beyond_liquidation", "partial", "no_stop", "orphan"]
    order_id: int | None = None
    side: str | None = None
    stop_price: float | None = None
    stop_lots: int | None = None
    position_lots: float | None = None
    mark_price: float | None = None
    distance_pct: float | None = Field(None, description="% the price must still move to reach the stop.")
    liquidation_price: float | None = None
    near_hours: int | None = Field(None, description="Hours (of those looked at) the price came within 1% of the stop.")
    reached_hours: int | None = Field(None, description="Hours the price reached the stop (it would have fired).")
    hours_looked_at: int | None = None
    text: str


class StopHealth(BaseModel):
    lines: list[StopHealthLine]
    note: str


class GuardRequest(RequestModel):
    symbol: str = Field(min_length=4, max_length=12, description="A perpetual future: BTCUSD, ETHUSD, XRPUSD, SOLUSD or XAUTUSD.")
    side: Literal["buy", "sell"] = Field(description="buy = go long (or close a short), sell = go short (or close a long).")
    lots: int = Field(gt=0, le=100, description="How many lots (BTC 0.001, ETH 0.01, XRP/SOL 1, XAUT 0.001 each).")
    max_loss_usd: float = Field(gt=0, le=10_000_000, description="The most the whole account may lose on a bad day ($), "
                                                                 "with this order added.")


class GuardSend(GuardRequest):
    confirm_token: str = Field(min_length=8, max_length=128)


class GuardPlan(BaseModel):
    decision: Literal["allowed", "blocked", "no_number"]
    symbol: str
    side: str
    lots: int
    mark_price: float | None
    max_loss_usd: float
    worst_before_usd: float | None = Field(description="Worst scenario of the account as it is now (open stops counted).")
    worst_before_scenario: str | None
    worst_after_usd: float | None = Field(description="Worst scenario with this order added (the new lots have no stop).")
    worst_after_scenario: str | None
    max_lots_that_fit: int | None = Field(description="The most lots of this order that keep the worst scenario inside "
                                                      "your limit (0 = none; None = no number).")
    can_send: bool
    confirm_token: str | None
    explanation: str


class GuardSent(BaseModel):
    done: list[str]
    plan: GuardPlan


class HedgeSent(BaseModel):
    done: list[str]
    plan: HedgePlan
