import time

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.database.models import CrashTestResult
from app.engines.crash_test import ENGINE_VERSION
from app.engines.runner import (
    MarketCache,
    RunSettings,
    load_scenarios,
    load_strategies,
    run_strategy,
)
from app.schemas.crash_test import (
    CrashTestRequest,
    CrashTestResponse,
    CrashTestResultRead,
    ScenarioOutcomeRead,
)

router = APIRouter(tags=["Crash tests"])


def scenarios_or_error(db: Session, scenario_ids: list[int] | None):
    scenarios = load_scenarios(db, scenario_ids)
    if scenario_ids:
        missing = set(scenario_ids) - {s.id for s in scenarios}
        if missing:
            raise HTTPException(status_code=404, detail=f"Scenarios not found: {sorted(missing)}")
    if not scenarios:
        raise HTTPException(
            status_code=422,
            detail="There are no scenarios yet. Add some with POST /scenarios/standard.",
        )
    return scenarios


@router.post("/strategies/{strategy_id}/crash-test", response_model=CrashTestResponse)
def run_crash_test(
    strategy_id: int,
    body: CrashTestRequest | None = None,
    db: Session = Depends(get_db),
):
    started = time.perf_counter()
    body = body or CrashTestRequest()
    strategy = load_strategies(db, [strategy_id]).get(strategy_id)
    if strategy is None:
        raise HTTPException(status_code=404, detail=f"Strategy {strategy_id} not found")
    scenarios = scenarios_or_error(db, body.scenario_ids)

    settings = RunSettings(
        method=body.method,
        capital_usd=body.capital_usd,
        spot=body.spot,
        volatility_pct=body.volatility_pct,
        near_miss_window_days=body.near_miss_window_days,
        trades_to_test=body.trades_to_test,
        stop_loss_pct=body.stop_loss_pct,
        use_position_model=body.use_position_model,
    )
    cache = MarketCache(db, settings.interval)
    outcomes = run_strategy(strategy, scenarios, settings, cache)

    results = [ScenarioOutcomeRead.model_validate(o) for o in outcomes]
    strategy_id, strategy_name = strategy.id, strategy.name
    if body.save:
        rows = [
            CrashTestResult(
                strategy_id=strategy.id,
                scenario_id=o.scenario_id,
                loss_pct=o.loss_pct,
                loss_low_pct=o.loss_low_pct,
                loss_high_pct=o.loss_high_pct,
                near_miss_count=o.near_miss_count,
                near_miss_window_days=o.near_miss_window_days,
                has_enough_data=o.has_enough_data,
                explanation=o.explanation,
                based_on=o.based_on,
                engine_version=ENGINE_VERSION,
            )
            for o in outcomes
        ]
        db.add_all(rows)
        db.flush()
        for result, row in zip(results, rows):
            result.result_id = row.id
        db.commit()

    return CrashTestResponse(
        strategy_id=strategy_id,
        strategy_name=strategy_name,
        method=body.method,
        capital_usd=body.capital_usd,
        engine_version=ENGINE_VERSION,
        results=results,
        took_ms=round((time.perf_counter() - started) * 1000, 2),
        engine_ms=round(cache.engine_seconds * 1000, 3),
    )


@router.get("/crash-test-results", response_model=list[CrashTestResultRead])
def list_results(
    strategy_id: int | None = None,
    scenario_id: int | None = None,
    latest_only: bool = Query(
        default=True, description="Only the newest result for each strategy + scenario"
    ),
    limit: int = Query(default=200, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    query = select(CrashTestResult)
    if strategy_id is not None:
        query = query.where(CrashTestResult.strategy_id == strategy_id)
    if scenario_id is not None:
        query = query.where(CrashTestResult.scenario_id == scenario_id)
    if latest_only:
        query = query.ext(
            distinct_on(CrashTestResult.strategy_id, CrashTestResult.scenario_id)
        ).order_by(
            CrashTestResult.strategy_id,
            CrashTestResult.scenario_id,
            CrashTestResult.calculated_at.desc(),
            CrashTestResult.id.desc(),
        )
    else:
        query = query.order_by(CrashTestResult.calculated_at.desc(), CrashTestResult.id.desc())
    return db.scalars(query.limit(limit)).all()


@router.get("/crash-test-results/{result_id}", response_model=CrashTestResultRead)
def read_result(result_id: int, db: Session = Depends(get_db)):
    result = db.get(CrashTestResult, result_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"Crash test result {result_id} not found")
    return result


@router.delete("/crash-test-results/{result_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_result(result_id: int, db: Session = Depends(get_db)):
    result = db.get(CrashTestResult, result_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"Crash test result {result_id} not found")
    db.delete(result)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
