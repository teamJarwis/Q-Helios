import itertools

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.database.connection import get_db
from app.database.models import RiskCard

router = APIRouter(tags=["Marketplace"])

CAVEAT = ("Percentages are measured on a $1,000 stake and assumed to scale with the money subscribed; "
          "real margins differ by strategy, so treat these as rough sizes, not exact amounts.")


class StrategyMoney(BaseModel):
    strategy_id: int
    strategy_name: str
    subscribers: int | None
    total_subscribed_usd: float | None
    var_99_pct: float | None
    money_at_risk_99_usd: float | None


class ScenarioMoney(BaseModel):
    scenario_id: int
    scenario_name: str
    marketplace_pnl_usd: float
    strategies_losing: int


class CrowdedPair(BaseModel):
    strategy_a: int
    strategy_b: int
    names: list[str]
    scenario_name: str
    together_usd: float
    message: str


class MarketplaceRisk(BaseModel):
    strategies: int
    total_subscribed_usd: float
    total_money_at_risk_99_usd: float
    by_strategy: list[StrategyMoney]
    worst_scenarios: list[ScenarioMoney]
    crowded_pairs: list[CrowdedPair]
    crowded_pairs_total: int
    caveat: str


@router.get("/marketplace/risk", response_model=MarketplaceRisk)
def marketplace_risk(threshold_pct: float = Query(default=20, gt=0, le=100), top: int = Query(default=5, ge=1, le=50),
                     db: Session = Depends(get_db)):
    cards = db.scalars(select(RiskCard).options(joinedload(RiskCard.strategy))).all()
    money = {c.strategy_id: float(c.total_subscribed_usd or 0) for c in cards}
    names = {c.strategy_id: c.strategy.name for c in cards}

    by_strategy = sorted((StrategyMoney(
        strategy_id=c.strategy_id, strategy_name=c.strategy.name, subscribers=c.subscribers,
        total_subscribed_usd=float(c.total_subscribed_usd) if c.total_subscribed_usd is not None else None,
        var_99_pct=float(c.var_99_pct) if c.var_99_pct is not None else None,
        money_at_risk_99_usd=float(c.money_at_risk_99_usd) if c.money_at_risk_99_usd is not None else None,
    ) for c in cards), key=lambda s: s.money_at_risk_99_usd if s.money_at_risk_99_usd is not None else 0)

    losses: dict[int, dict[int, float]] = {}
    scenario_names: dict[int, str] = {}
    for c in cards:
        for line in c.crash:
            if line["has_enough_data"] and line["loss_pct"] is not None:
                losses.setdefault(line["scenario_id"], {})[c.strategy_id] = line["loss_pct"]
                scenario_names[line["scenario_id"]] = line["scenario_name"]
    scenarios = sorted((ScenarioMoney(
        scenario_id=sid, scenario_name=scenario_names[sid],
        marketplace_pnl_usd=round(sum(money[i] * pct / 100 for i, pct in by.items()), 2),
        strategies_losing=sum(pct < 0 for pct in by.values()),
    ) for sid, by in losses.items()), key=lambda s: s.marketplace_pnl_usd)

    pairs = []
    for a, b in itertools.combinations(sorted(money), 2):
        shared = [(sid, money[a] * by[a] / 100 + money[b] * by[b] / 100)
                  for sid, by in losses.items()
                  if a in by and b in by and by[a] <= -threshold_pct and by[b] <= -threshold_pct]
        if shared:
            sid, usd = min(shared, key=lambda x: x[1])
            pairs.append(CrowdedPair(
                strategy_a=a, strategy_b=b, names=[names[a], names[b]], scenario_name=scenario_names[sid],
                together_usd=round(usd, 2),
                message=(f"{names[a]} and {names[b]} both lose {threshold_pct:g}% or more on {len(shared)} "
                         f"scenario{'s' if len(shared) != 1 else ''}; on {scenario_names[sid]} their subscribers "
                         f"would lose about ${abs(usd):,.0f} together.")))
    pairs.sort(key=lambda p: p.together_usd)

    return MarketplaceRisk(
        strategies=len(cards), total_subscribed_usd=round(sum(money.values()), 2),
        total_money_at_risk_99_usd=round(sum(s.money_at_risk_99_usd or 0 for s in by_strategy), 2),
        by_strategy=by_strategy, worst_scenarios=scenarios[:top], crowded_pairs=pairs[:top],
        crowded_pairs_total=len(pairs), caveat=CAVEAT,
    )
