from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.database.connection import get_db
from app.database.models import RiskCard
from app.engines import desk
from app.evaluation import stake

router = APIRouter(tags=["Risk desk"])

NOTE = ("Counts are subscriptions (one person in two strategies counts twice: Delta doesn't publish who subscribes). "
        "Wiped out = the loss reaches −100% of the money put in (positions liquidated). Losses are in Delta's terms "
        "(% of the money put in), converted from the crash test with each strategy's margin learned from its published "
        "trade results; with Delta's own margin data they become exact.")


class DeskLineRead(BaseModel):
    strategy_id: int
    strategy_name: str
    loss_pct: float | None
    subscribers: int
    subscribed_usd: float
    pnl_usd: float | None
    stake_1000_pct: float | None = None
    in_delta_terms: bool = False


class DeskDayRead(BaseModel):
    scenario_id: int
    scenario_name: str
    strategies: int
    strategies_losing: int
    subscriptions_losing: int
    subscriptions_half: int
    subscriptions_wiped: int
    pnl_usd: float
    wiped_usd: float
    no_number: int
    lines: list[DeskLineRead] = []


class DeskRead(BaseModel):
    total_subscriptions: int
    total_subscribed_usd: float
    days: list[DeskDayRead]
    note: str


def _days(db: Session):
    cards = db.scalars(select(RiskCard).options(joinedload(RiskCard.strategy))).unique().all()
    learned = stake.factors()
    factors = {c.strategy_id: learned[c.strategy.name].factor for c in cards if c.strategy.name in learned}
    by_scenario: dict[int, tuple[str, list]] = {}
    for c in cards:
        for r in c.crash or []:
            name, rows = by_scenario.setdefault(r["scenario_id"], (r["scenario_name"], []))
            loss = r.get("loss_pct") if r.get("has_enough_data") else None
            rows.append((c.strategy_id, c.strategy.name, loss, c.subscribers, c.total_subscribed_usd))
    days = [desk.desk_day(sid, name, rows, factors) for sid, (name, rows) in by_scenario.items()]
    return sorted(days, key=lambda d: d.pnl_usd), cards


@router.get("/risk-desk", response_model=DeskRead)
def risk_desk(db: Session = Depends(get_db)):
    days, cards = _days(db)
    return DeskRead(total_subscriptions=sum(c.subscribers or 0 for c in cards),
                    total_subscribed_usd=round(sum(float(c.total_subscribed_usd or 0) for c in cards), 2),
                    days=[DeskDayRead(**{**d.__dict__, "lines": []}) for d in days], note=NOTE)


@router.get("/risk-desk/{scenario_id}", response_model=DeskDayRead)
def risk_desk_day(scenario_id: int, db: Session = Depends(get_db)):
    days, _ = _days(db)
    for d in days:
        if d.scenario_id == scenario_id:
            return DeskDayRead(**{**d.__dict__, "lines": [DeskLineRead(**x.__dict__) for x in d.lines]})
    raise HTTPException(status_code=404, detail=f"Scenario {scenario_id} has no stored results")


class DeskValueRead(BaseModel):
    scenario_id: int
    scenario_name: str
    stop_pct: float
    subscriptions_wiped_before: int
    subscriptions_wiped_after: int
    subscriptions_kept_from_wipeout: int
    subscriptions_half_before: int
    subscriptions_half_after: int
    stop_orders_fired: int
    pnl_before_usd: float
    pnl_after_usd: float
    money_kept_usd: float
    leave_pct: float | None
    subscriptions_kept_on_marketplace: float | None
    order_fee_usd: float | None
    fees_usd: float | None
    explanation: str


@router.get("/risk-desk/{scenario_id}/value", response_model=DeskValueRead)
def risk_desk_value(scenario_id: int,
                    stop_pct: float = Query(20, ge=5, le=95, description="The stop-loss slider on every subscription (%)."),
                    leave_pct: float | None = Query(None, ge=0, le=100, description="YOUR assumption: % of wiped-out "
                                                    "subscribers who leave the Marketplace. Left empty, nothing is assumed."),
                    order_fee_usd: float | None = Query(None, ge=0, le=1000, description="YOUR assumption: Delta's fee "
                                                        "per stop order ($). Left empty, no revenue is shown."),
                    db: Session = Depends(get_db)):
    days, _ = _days(db)
    day = next((d for d in days if d.scenario_id == scenario_id), None)
    if day is None:
        raise HTTPException(status_code=404, detail=f"Scenario {scenario_id} has no stored results")
    v = desk.with_stops(day, stop_pct)
    kept = None if leave_pct is None else round(v.subscriptions_kept_from_wipeout * leave_pct / 100, 1)
    fees = None if order_fee_usd is None else round(v.stop_orders_fired * order_fee_usd, 2)
    text = (f"On {day.scenario_name}, with a {stop_pct:g}% stop on every subscription: "
            f"{v.subscriptions_wiped_before:,} subscriptions wiped out become {v.subscriptions_wiped_after:,}, "
            f"losing half or more goes from {v.subscriptions_half_before:,} to {v.subscriptions_half_after:,}, "
            f"subscribers keep ${v.money_kept_usd:,.0f} they would have lost, and {v.stop_orders_fired:,} "
            f"subscriptions' stops fire as orders on Delta.")
    if kept is not None:
        text += (f" If {leave_pct:g}% of wiped-out subscribers leave (your assumption), about {kept:,.0f} more stay "
                 f"on the Marketplace.")
    if fees is not None:
        text += f" At ${order_fee_usd:g} per order (your assumption), the stops bring ${fees:,.2f} in fees."
    text += (" Best case for a stop: a very fast move can jump past it. Counts are subscriptions, from the crash test "
             "and Delta's published subscriber numbers; nothing here is a forecast.")
    return DeskValueRead(scenario_id=day.scenario_id, scenario_name=day.scenario_name, leave_pct=leave_pct,
                         subscriptions_kept_on_marketplace=kept, order_fee_usd=order_fee_usd, fees_usd=fees,
                         explanation=text, **v.__dict__)
