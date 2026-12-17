from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.database.connection import get_db
from app.database.models import RiskCard
from app.engines import sizing

router = APIRouter(tags=["Size to my limit"])

MEASURES = {
    "worst_tested_day": "its worst tested day",
    "one_in_100_day": "the average of its worst 1 day in 100",
}


class SizeLineRead(BaseModel):
    measure: str
    measure_words: str
    loss_pct: float | None
    max_amount_usd: float | None
    fits: bool | None


class SizeResponse(BaseModel):
    strategy_id: int
    strategy_name: str
    max_loss_usd: float
    amount_usd: float | None
    stop_loss_pct: float | None
    lines: list[SizeLineRead]
    max_amount_usd: float | None
    decision: str
    explanation: str


def _usd(v: float) -> str:
    return f"${v:,.0f}" if v >= 10 else f"${v:,.2f}"


@router.get("/strategies/{strategy_id}/size", response_model=SizeResponse)
def size_to_limit(strategy_id: int,
                  max_loss_usd: float = Query(gt=0, le=10_000_000, description="The most you can lose on a bad day ($)."),
                  amount_usd: float | None = Query(None, gt=0, le=100_000_000, description="The amount you plan to put in."),
                  stop_loss_pct: float | None = Query(None, ge=5, le=95, description="Your stop-loss slider (5–95%)."),
                  db: Session = Depends(get_db)):
    card = db.scalars(select(RiskCard).where(RiskCard.strategy_id == strategy_id)
                      .options(joinedload(RiskCard.strategy))).first()
    if card is None:
        raise HTTPException(status_code=404, detail=f"No risk card for strategy {strategy_id} yet (scored every hour).")
    name = card.strategy.name
    raw = {
        "worst_tested_day": None if card.worst_scenario_loss_pct is None else float(card.worst_scenario_loss_pct),
        "one_in_100_day": None if card.es_99_pct is None else float(card.es_99_pct),
    }
    lines = [sizing.size_line(m, raw[m], max_loss_usd, amount_usd, stop_loss_pct) for m in MEASURES]
    most = sizing.tightest(lines)
    known = [l for l in lines if l.loss_pct is not None]

    stop_words = f" with a {stop_loss_pct:g}% stop-loss" if stop_loss_pct else ""
    if not known:
        decision = "no_number"
        text = f"No number: {name} has no crash-test result to size from yet, and Q-Helios won't guess."
    elif most is None:
        decision = "no_ceiling"
        text = (f"In these measures {name} doesn't lose{stop_words}, so they set no ceiling on the amount. "
                f"That is the past replayed, not a promise.")
    else:
        binding = min((l for l in lines if l.max_amount_usd is not None), key=lambda l: l.max_amount_usd)
        text = (f"At most {_usd(most)} in {name}{stop_words} keeps a loss like {MEASURES[binding.measure]} "
                f"({binding.loss_pct:.1f}%) inside your {_usd(max_loss_usd)}.")
        if amount_usd is None:
            decision = "fits"
        elif amount_usd <= most + 0.005:
            decision = "fits"
            text += f" Your {_usd(amount_usd)} fits: such a day would cost about {_usd(amount_usd * -binding.loss_pct / 100)}."
        else:
            decision = "resize"
            text += (f" Your {_usd(amount_usd)} is bigger: such a day would cost about "
                     f"{_usd(amount_usd * -binding.loss_pct / 100)}. To stay inside your limit, the amount would be "
                     f"{_usd(most)} (or a tighter stop-loss).")
    if stop_loss_pct:
        text += " A very fast move can jump past a stop, so a real loss can be a bit bigger."
    text += " Losses are % of the money put in, measured on a $1,000 stake; this is a calculation, not advice."

    return SizeResponse(
        strategy_id=strategy_id, strategy_name=name, max_loss_usd=max_loss_usd, amount_usd=amount_usd,
        stop_loss_pct=stop_loss_pct,
        lines=[SizeLineRead(measure=l.measure, measure_words=MEASURES[l.measure], loss_pct=l.loss_pct,
                            max_amount_usd=l.max_amount_usd, fits=l.fits) for l in lines],
        max_amount_usd=most, decision=decision, explanation=text,
    )
