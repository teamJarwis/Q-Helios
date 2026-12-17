from itertools import combinations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.label import TOGETHER_PCT, Label, _bad, _cards, build_label
from app.database.connection import get_db
from app.engines.risk_runner import past_monthly_return
from app.engines.runner import load_strategies

router = APIRouter(tags=["Compare"])


class CompareItem(BaseModel):
    label: Label
    past_return_30d_pct: float | None
    past_trades_90d: int


class ComparePair(BaseModel):
    a_id: int
    a_name: str
    b_id: int
    b_name: str
    both_lose_20_scenarios: int
    worst_together_scenario: str | None
    worst_together_usd: float | None
    note: str


class Compare(BaseModel):
    items: list[CompareItem]
    pairs: list[ComparePair]
    note: str


@router.get("/compare", response_model=Compare)
def compare(ids: str = Query(description="2 to 4 strategy ids, comma separated, e.g. 301,305"),
            db: Session = Depends(get_db)):
    try:
        wanted = list(dict.fromkeys(int(x) for x in ids.split(",") if x.strip()))
    except ValueError:
        raise HTTPException(status_code=422, detail="ids must be strategy numbers separated by commas, e.g. 301,305")
    if not 2 <= len(wanted) <= 4:
        raise HTTPException(status_code=422, detail="Pick 2 to 4 different strategies to compare.")
    cards = _cards(db)
    by_id = {c.strategy_id: c for c in cards}
    missing = [i for i in wanted if i not in by_id]
    if missing:
        raise HTTPException(status_code=404, detail=f"No risk card yet for strategy {', '.join(map(str, missing))}")
    full = load_strategies(db, wanted)
    items = []
    for i in wanted:
        ret, n = past_monthly_return(full[i])
        items.append(CompareItem(label=build_label(by_id[i], cards, db), past_trades_90d=n,
                                 past_return_30d_pct=None if ret is None else round(ret, 2)))
    pairs = []
    for a, b in combinations(wanted, 2):
        ca, cb = by_id[a], by_id[b]
        la = {r["scenario_id"]: r for r in ca.crash or [] if r.get("has_enough_data") and r.get("loss_pct") is not None}
        lb = {r["scenario_id"]: r for r in cb.crash or [] if r.get("has_enough_data") and r.get("loss_pct") is not None}
        shared = [k for k in la if k in lb and la[k]["loss_pct"] < 0 and lb[k]["loss_pct"] < 0]
        worst = min(shared, key=lambda k: la[k]["loss_pct"] + lb[k]["loss_pct"], default=None)
        joint = None if worst is None else round((la[worst]["loss_pct"] + lb[worst]["loss_pct"]) * 10, 2)
        pairs.append(ComparePair(
            a_id=a, a_name=ca.strategy.name, b_id=b, b_name=cb.strategy.name,
            both_lose_20_scenarios=len(_bad(ca) & _bad(cb)),
            worst_together_scenario=None if worst is None else la[worst]["scenario_name"],
            worst_together_usd=joint,
            note=f"Scenarios where both lose {-TOGETHER_PCT:g}% or more of a $1,000 stake; the worst-together figure "
                 f"is $1,000 in each, on a day when both lose (none = they never lose on the same stored day)."))
    return Compare(items=items, pairs=pairs, note=(
        "Side by side from the same engines as each risk label. Nothing here says which to pick: no winner, no "
        "ranking. Past returns are what the published trades made, not a forecast. Facts, not advice."))
