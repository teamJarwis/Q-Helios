from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.api.drift import strategy_drift
from app.database.connection import get_db
from app.database.models import RiskCard
from app.engines.runner import load_strategies
from app.evaluation import evidence as ev
from app.evaluation import stake

router = APIRouter(tags=["Risk label"])

SPEC = "q-helios-label/1"
TOGETHER_PCT = -20.0
NOTE = ("Facts from Q-Helios' engines, not advice and not a forecast. Losses are % of the money put in on Delta, using the "
        "strategy's margin learned from its own published trade results (exact with Delta's own margin data); the "
        "$1,000-stake figures are the crash test as measured.")


class Together(BaseModel):
    strategy_id: int
    strategy_name: str
    shared_scenarios: int


class Label(BaseModel):
    spec: str
    strategy_id: int
    strategy_name: str
    coin: str
    as_of: datetime | None
    card_returns_7d_pct: float | None
    card_drawdown_pct: float | None
    subscribers: int | None
    subscribed_usd: float | None
    worst_tested_day_pct: float | None
    worst_tested_day: str | None
    one_in_100_day_pct: float | None
    stake_factor: float | None
    worst_tested_day_delta_pct: float | None
    one_in_100_day_delta_pct: float | None
    can_lose_everything: bool | None
    summary: str | None
    near_misses: int | None
    falls_together_with: list[Together]
    hidden_bad_weeks: int | None
    looked_fine_days: int | None
    worst_hidden_week_pct: float | None
    behaviour_alarm: str | None
    behaviour_headline: str | None
    check_url: str
    note: str


def _f(x):
    return None if x is None else float(x)


def _bad(card: RiskCard) -> set[int]:
    return {r["scenario_id"] for r in card.crash or []
            if r.get("has_enough_data") and r.get("loss_pct") is not None and r["loss_pct"] <= TOGETHER_PCT}


def build_label(card: RiskCard, cards: list[RiskCard], db: Session, with_alarm: bool = True) -> Label:
    s = card.strategy
    lines = [r for r in card.crash or [] if r.get("has_enough_data") and r.get("loss_pct") is not None]
    worst = min(lines, key=lambda r: r["loss_pct"], default=None)
    own = [r for r in lines if r["scenario_name"].startswith(f"{s.underlying} ") and "10%" in r["scenario_name"]]
    near = max((r.get("near_miss_count") or 0 for r in own), default=None)
    mine = _bad(card)
    together = sorted((Together(strategy_id=c.strategy_id, strategy_name=c.strategy.name,
                                shared_scenarios=len(mine & _bad(c)))
                       for c in cards if c.strategy_id != card.strategy_id and mine & _bad(c)),
                      key=lambda t: -t.shared_scenarios)[:3]
    full = load_strategies(db, [s.id])[s.id]
    hidden = ev.hidden_weeks(s.name, *ev.strategy_results(full))
    learned = stake.factors().get(s.name)
    factor = None if learned is None else learned.factor
    worst_pct = None if worst is None else worst["loss_pct"]
    alarm = headline = None
    if with_alarm:
        try:
            d = strategy_drift(s.id, recent=10, db=db)
            alarm, headline = d.status, d.headline
        except HTTPException:
            pass
    return Label(
        spec=SPEC, strategy_id=s.id, strategy_name=s.name, coin=s.underlying, as_of=card.calculated_at,
        card_returns_7d_pct=_f(s.returns_7d_pct), card_drawdown_pct=_f(s.drawdown_pct),
        subscribers=card.subscribers, subscribed_usd=_f(card.total_subscribed_usd),
        worst_tested_day_pct=None if worst is None else worst["loss_pct"],
        worst_tested_day=None if worst is None else worst["scenario_name"],
        one_in_100_day_pct=_f(card.var_99_pct), stake_factor=factor,
        worst_tested_day_delta_pct=stake.in_delta_terms(worst_pct, factor),
        one_in_100_day_delta_pct=stake.in_delta_terms(_f(card.var_99_pct), factor),
        can_lose_everything=None if worst is None else
        (stake.in_delta_terms(worst_pct, factor) if factor else worst_pct) <= -99.5,
        summary=stake.plain_summary(
            stake.in_delta_terms(worst_pct, factor) if factor else worst_pct,
            stake.in_delta_terms(_f(card.var_95_pct), factor) if factor else _f(card.var_95_pct)),
        near_misses=near, falls_together_with=together,
        hidden_bad_weeks=None if hidden is None else hidden.hidden_bad_weeks,
        looked_fine_days=None if hidden is None else hidden.looked_fine_days,
        worst_hidden_week_pct=None if hidden is None else hidden.worst_next_week_pct,
        behaviour_alarm=alarm, behaviour_headline=headline, check_url=f"/app/#/check/{s.id}", note=NOTE)


def _cards(db: Session) -> list[RiskCard]:
    return list(db.scalars(select(RiskCard).options(joinedload(RiskCard.strategy))).unique().all())


@router.get("/label/strategies/{strategy_id}", response_model=Label)
def strategy_label(strategy_id: int, db: Session = Depends(get_db)):
    cards = _cards(db)
    card = next((c for c in cards if c.strategy_id == strategy_id), None)
    if card is None:
        raise HTTPException(status_code=404, detail=f"No risk card for strategy {strategy_id} yet")
    return build_label(card, cards, db)


@router.get("/label", response_model=list[Label])
def all_labels(db: Session = Depends(get_db)):
    cards = _cards(db)
    labels = [build_label(c, cards, db, with_alarm=False) for c in cards]
    return sorted(labels, key=lambda x: x.worst_tested_day_pct if x.worst_tested_day_pct is not None else 0)
