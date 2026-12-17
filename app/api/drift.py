import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.database.models import Strategy
from app.engines import drift
from app.engines import drift_runner as dr
from app.engines.runner import MarketCache, load_strategies
from app.schemas.drift import (
    AlarmHistoryRead, BehaviourRead, ConditionsRead, DriftResponse, DriftSummary, DriftSummaryRow, NeighbourRead,
    ResultsRead, TradePoint,
)

router = APIRouter(tags=["Behaviour alarm"])

GUARDRAIL = (" This is a statistical alarm, not a forecast: it can fire on a run of bad luck and stay quiet before "
             "a loss. It never acts by itself; what to do (watch, set a rule, stop) is the trader's choice.")


def when(epoch: float | None) -> datetime | None:
    return datetime.fromtimestamp(epoch, timezone.utc) if epoch else None


def history_read(h: drift.AlarmHistory) -> AlarmHistoryRead:
    return AlarmHistoryRead(**h.__dict__, text=dr.alarm_text(h))


def results_read(r: drift.ResultsCheck) -> ResultsRead:
    return ResultsRead(has_enough_data=r.has_enough_data, status=r.status, recent_trades=r.recent_trades,
                       baseline_trades=r.baseline_trades, recent_from=when(r.recent_from),
                       recent_avg_pct=r.recent_avg_pct, baseline_avg_pct=r.baseline_avg_pct,
                       recent_win_pct=r.recent_win_pct, baseline_win_pct=r.baseline_win_pct, p_value=r.p_value,
                       slide_started_at=when(r.slide_started_at), text=dr.results_text(r))


def conditions_read(c: drift.ConditionsCheck, coin: str, as_of: float | None) -> ConditionsRead:
    now = c.now or (None, None, None)
    return ConditionsRead(
        has_enough_data=c.has_enough_data, status=c.status, as_of=when(as_of),
        vol_24h_now=round(now[0], 4) if now[0] is not None else None,
        ret_24h_now=round(now[1], 3) if now[1] is not None else None,
        ret_7d_now=round(now[2], 3) if now[2] is not None else None,
        vol_percentile=c.vol_percentile,
        similar_trades=[NeighbourRead(opened_at=when(n.opened_at), roi_pct=n.roi_pct, vol_24h=round(n.vol_24h, 4),
                                      ret_24h=round(n.ret_24h, 3), ret_7d=round(n.ret_7d, 3), distance=n.distance)
                        for n in c.neighbours],
        similar_loss_pct=c.similar_loss_pct, usual_loss_pct=c.usual_loss_pct, model_usable=c.usable,
        tested_on=c.tested_on, knn_brier=c.knn_brier, usual_brier=c.usual_brier,
        text=dr.conditions_text(c, coin, as_of))


@router.get("/strategies/{strategy_id}/drift", response_model=DriftResponse)
def strategy_drift(strategy_id: int, recent: int = Query(drift.RECENT, ge=5, le=50), db: Session = Depends(get_db)):
    started = time.perf_counter()
    strategy = load_strategies(db, [strategy_id]).get(strategy_id)
    if strategy is None:
        raise HTTPException(status_code=404, detail=f"Strategy {strategy_id} not found")
    cache = MarketCache(db, "1h")
    cache.preload({strategy.underlying})
    found = dr.check_strategy(strategy, cache, recent)
    explanation = (f"{strategy.name} is compared only with its own past: its results, how it trades, and the market "
                   f"it is trading in now." + GUARDRAIL)
    return DriftResponse(
        strategy_id=strategy.id, strategy_name=strategy.name, coin=strategy.underlying, status=found["status"],
        headline=found["headline"], results=results_read(found["results"]),
        behaviour=[BehaviourRead(**b.__dict__, text=dr.behaviour_text(b)) for b in found["behaviour"]],
        conditions=conditions_read(found["conditions"], strategy.underlying, found["now_as_of"]),
        alarm_history=history_read(found["history"]),
        trades=[TradePoint(opened_at=when(t.opened_at), roi_pct=round(t.roi_pct, 3)) for t in found["trades"]],
        recent_trades=recent, explanation=explanation,
        took_ms=round((time.perf_counter() - started) * 1000, 1))


@router.get("/drift", response_model=DriftSummary)
def all_drift(db: Session = Depends(get_db)):
    started = time.perf_counter()
    strategies = load_strategies(db, list(db.scalars(select(Strategy.id)).all()))
    cache = MarketCache(db, "1h")
    cache.preload({s.underlying for s in strategies.values()})
    rows, points, groups = [], [], []
    for s in sorted(strategies.values(), key=lambda s: s.name):
        found = dr.check_strategy(s, cache)
        points += found["alarm_points"]
        groups.append(found["alarm_points"])
        r = found["results"]
        rows.append(DriftSummaryRow(strategy_id=s.id, strategy_name=s.name, coin=s.underlying,
                                    status=found["status"], headline=found["headline"],
                                    recent_avg_pct=r.recent_avg_pct, baseline_avg_pct=r.baseline_avg_pct,
                                    p_value=r.p_value))
    order = {"changed": 0, "watch": 1, "normal": 2, "no number": 3}
    rows.sort(key=lambda x: (order[x.status], x.strategy_name))
    counts = {k: sum(x.status == k for x in rows) for k in order}
    history = drift.summarise_alarms(points)
    history.luck_p = drift.luck_test(groups)
    return DriftSummary(
        strategies=rows, counts=counts, alarm_history=history_read(history),
        explanation=("Each strategy is compared with its own past (last 10 trades vs the ones before, how it trades, "
                     "and today's market vs the markets it traded in). The alarm-history line replays the results "
                     "alarm through every strategy's past, using only trades known at each point." + GUARDRAIL),
        took_ms=round((time.perf_counter() - started) * 1000, 1))
