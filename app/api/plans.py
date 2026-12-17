import time

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.database.models import Strategy
from app.engines.plans import make_plans
from app.engines.risk_runner import average_trade_roi, holdings_paths, leaning_side
from app.engines.runner import MarketCache, RunSettings, load_strategies
from app.schemas.plans import PlanAmount, PlanHolding, PlanRead, WhatIfRequest, WhatIfResponse

router = APIRouter(tags=["What-if plans"])


def what_if(db: Session, holdings: list[PlanHolding], body: WhatIfRequest) -> WhatIfResponse:
    started = time.perf_counter()
    ids = [h.strategy_id for h in holdings]
    if len(set(ids)) != len(ids):
        raise HTTPException(status_code=422, detail="Each strategy can appear only once")
    others = [i for i in db.scalars(select(Strategy.id)).all() if i not in ids] if body.include_other_strategies else []
    strategies = load_strategies(db, ids + others)
    missing = [i for i in ids if i not in strategies]
    if missing:
        raise HTTPException(status_code=404, detail=f"Strategies not found: {missing}")

    settings = RunSettings(capital_usd=body.capital_usd, volatility_pct=body.volatility_pct,
                           trades_to_test=body.trades_to_test, use_position_model=body.use_position_model)
    cache = MarketCache(db, settings.interval)
    ordered = [strategies[i] for i in ids] + [strategies[i] for i in others]
    cache.preload({p.underlying for s in ordered for p in s.positions} | {s.underlying for s in ordered})
    kept, matrix, days, left_out = holdings_paths(ordered, settings, cache, body.days, body.horizon_hours)

    kept_ids = [s.id for s in kept]
    held = [h for h in holdings if h.strategy_id in kept_ids]
    without = [i for i in ids if i in left_out]
    if not held:
        return WhatIfResponse(has_enough_data=False, days_used=days, horizon_hours=body.horizon_hours, plans=[],
                              strategies_without_data=without,
                              explanation="No number: none of these strategies has enough data.",
                              took_ms=_ms(started))
    order = [kept_ids.index(h.strategy_id) for h in held] + \
            [k for k, s in enumerate(kept) if s.id not in {h.strategy_id for h in held}]
    names = {s.id: s.name for s in kept}
    plans = make_plans(
        [kept[k].id for k in order], matrix[order], [h.amount_usd for h in held],
        [h.stop_loss_pct for h in held], [average_trade_roi(kept[k]) for k in order],
        held=len(held), max_share_pct=body.max_share_pct, names=names,
    )
    guessed = {s.id: side for s in kept if (side := leaning_side(s))}
    for p in plans:
        sides = {guessed[i] for i in p.amounts if i in guessed}
        if p.kind in ("safer_mix", "wider_mix") and sides == {"long", "short"}:
            p.notes.append("This mix leans on its strategies going different ways: some are going long (by the position model's "
                           "guess or their recent trades) and others short. If they switch sides, much of the protection goes.")
    reads = [PlanRead(kind=p.kind, title=p.title, var_99_usd=p.var_99_usd, es_99_usd=p.es_99_usd,
                      es_99_change_usd=p.es_99_change_usd,
                      past_trade_roi_pct=round(p.past_trade_roi_pct, 3) if p.past_trade_roi_pct is not None else None,
                      notes=p.notes,
                      holdings=[PlanAmount(strategy_id=i, strategy_name=names[i], amount_usd=a,
                                           stop_loss_pct=p.stops.get(i)) for i, a in p.amounts.items()])
             for p in plans]
    current, best = reads[0], (reads[1] if len(reads) > 1 else None)
    text = (f"Measured on {days:,} real {body.horizon_hours}-hour moves. As held now, the average loss on the "
            f"worst 1 day in 100 is ${abs(min(current.es_99_usd, 0)):,.0f} (ES 99%).")
    if best and best.es_99_change_usd > 0:
        text += (f" The option that cuts it most is '{best.title}': ${abs(min(best.es_99_usd, 0)):,.0f}"
                 f" (${best.es_99_change_usd:,.0f} less). Less risk usually means less profit too; compare"
                 f" the past average trade results. These are options, not advice: the choice is yours.")
    if without:
        text += f" Left out for lack of data: {len(without)} of your strategies."
    return WhatIfResponse(has_enough_data=True, days_used=days, horizon_hours=body.horizon_hours, plans=reads,
                          strategies_without_data=without, explanation=text, took_ms=_ms(started))


@router.post("/portfolio/what-if", response_model=WhatIfResponse)
def portfolio_what_if(body: WhatIfRequest, db: Session = Depends(get_db)):
    return what_if(db, body.holdings, body)


def _ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 1)
