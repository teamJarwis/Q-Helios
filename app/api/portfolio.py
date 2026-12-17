import time

import numpy as np
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.crash_tests import scenarios_or_error
from app.database.connection import get_db
from app.engines import portfolio as portfolio_engine
from app.engines.runner import MarketCache, RunSettings, load_strategies, run_strategy
from app.schemas.crash_test import (
    FallTogetherRead,
    PortfolioRequest,
    PortfolioResponse,
    ScenarioPortfolioRead,
)

router = APIRouter(prefix="/portfolio", tags=["Portfolio"])


@router.post("/crash-test", response_model=PortfolioResponse)
def portfolio_crash_test(body: PortfolioRequest, db: Session = Depends(get_db)):
    started = time.perf_counter()

    holdings = list(body.holdings)
    candidate_index = None
    if body.candidate is not None:
        if any(h.strategy_id == body.candidate.strategy_id for h in holdings):
            raise HTTPException(status_code=422, detail="The candidate is already in the holdings")
        candidate_index = len(holdings)
        holdings.append(body.candidate)

    ids = [h.strategy_id for h in holdings]
    if len(set(ids)) != len(ids):
        raise HTTPException(status_code=422, detail="Each strategy can appear only once")

    strategies = load_strategies(db, ids)
    missing = [i for i in ids if i not in strategies]
    if missing:
        raise HTTPException(status_code=404, detail=f"Strategies not found: {missing}")
    scenarios = scenarios_or_error(db, body.scenario_ids)

    settings = RunSettings(
        method=body.method,
        capital_usd=body.capital_usd,
        volatility_pct=body.volatility_pct,
        near_miss_window_days=body.near_miss_window_days,
        trades_to_test=body.trades_to_test,
        stop_loss_pct=body.stop_loss_pct,
        use_position_model=body.use_position_model,
    )
    cache = MarketCache(db, settings.interval)
    cache.preload({p.underlying for s in strategies.values() for p in s.positions}
                  | {s.underlying for s in strategies.values()})

    matrix = np.full((len(ids), len(scenarios)), np.nan)
    for row, sid in enumerate(ids):
        for col, outcome in enumerate(run_strategy(strategies[sid], scenarios, settings, cache)):
            if outcome.loss_pct is not None:
                matrix[row, col] = outcome.loss_pct

    engine_started = time.perf_counter()
    report = portfolio_engine.analyse(
        strategy_ids=ids,
        strategy_names=[strategies[i].name for i in ids],
        amounts_usd=[h.amount_usd for h in holdings],
        loss_pct=matrix,
        scenario_ids=[s.id for s in scenarios],
        scenario_names=[s.name for s in scenarios],
        threshold_pct=body.threshold_pct,
        candidate_index=candidate_index,
        max_pairs=body.max_pairs,
    )
    cache.engine_seconds += time.perf_counter() - engine_started

    amounts = np.array([h.amount_usd for h in holdings])
    by_strategy = amounts[:, None] * np.nan_to_num(matrix) / 100.0
    return PortfolioResponse(
        total_invested_usd=float(amounts.sum()),
        scenarios=[
            ScenarioPortfolioRead(
                scenario_id=s.id,
                scenario_name=s.name,
                pnl_usd=report.pnl_usd[j],
                pnl_pct=report.pnl_pct[j],
                by_strategy_usd={ids[i]: round(float(by_strategy[i, j]), 2) for i in range(len(ids))},
            )
            for j, s in enumerate(scenarios)
        ],
        worst_scenario_id=report.worst_scenario_id,
        worst_pnl_usd=report.worst_pnl_usd,
        strategy_worst_pct=report.strategy_worst_pct,
        diversification_ratio=report.diversification_ratio,
        loss_correlation=report.loss_correlation,
        strategy_order=ids,
        fall_together=[FallTogetherRead(**vars(p)) for p in report.fall_together],
        fall_together_total=report.fall_together_total,
        candidate_warning=report.candidate_warning,
        worst_without_candidate_usd=report.worst_without_candidate_usd,
        strategies_without_data=[ids[i] for i in range(len(ids)) if np.isnan(matrix[i]).all()],
        took_ms=round((time.perf_counter() - started) * 1000, 2),
        engine_ms=round(cache.engine_seconds * 1000, 3),
    )
