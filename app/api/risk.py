import time
from datetime import datetime, timezone

import numpy as np
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.database.connection import get_db
from app.database.models import RiskCard
from app.engines import risk
from app.engines.risk_runner import explain, load_moves, strategy_assets, strategy_paths
from app.engines.runner import MarketCache, RunSettings, load_strategies
from app.schemas.risk import (
    ContributionRead, GreeksRead, PortfolioRiskRequest, PortfolioRiskResponse, RiskCardRead, RiskSettings,
    StrategyRiskResponse,
)

router = APIRouter(tags=["Risk"])


def run_settings(body: RiskSettings) -> RunSettings:
    return RunSettings(capital_usd=body.capital_usd, volatility_pct=body.volatility_pct,
                       trades_to_test=body.trades_to_test, stop_loss_pct=body.stop_loss_pct,
                       use_position_model=body.use_position_model)


def when(epoch: int) -> datetime:
    return datetime.fromtimestamp(int(epoch), tz=timezone.utc)


@router.post("/strategies/{strategy_id}/risk", response_model=StrategyRiskResponse)
def strategy_risk(strategy_id: int, body: RiskSettings | None = None, db: Session = Depends(get_db)):
    started = time.perf_counter()
    body = body or RiskSettings()
    strategy = load_strategies(db, [strategy_id]).get(strategy_id)
    if strategy is None:
        raise HTTPException(status_code=404, detail=f"Strategy {strategy_id} not found")
    settings = run_settings(body)
    cache = MarketCache(db, settings.interval)
    ends, moves = load_moves(cache, strategy_assets(strategy, settings), body.days, body.horizon_hours)
    paths = strategy_paths(strategy, settings, cache, moves, body.horizon_hours)

    empty = dict(var_95_pct=None, var_99_pct=None, es_95_pct=None, es_99_pct=None, worst_pct=None,
                 worst_day_end=None, best_pct=None, var_99_low_pct=None, var_99_high_pct=None)
    if paths.path is None:
        return StrategyRiskResponse(
            strategy_id=strategy.id, strategy_name=strategy.name, has_enough_data=False,
            capital_usd=body.capital_usd, horizon_hours=body.horizon_hours, days_used=len(ends),
            period_start=None, period_end=None, **empty, greeks=[],
            explanation=f"No number: {paths.reason}. Q-Helios only shows a risk number when it has "
                        f"the data to back it up.",
            based_on=None, took_ms=_ms(started), engine_ms=cache.engine_seconds * 1000,
        )

    engine_started = time.perf_counter()
    dist = risk.summarise(paths.path)
    own_var99 = [risk.var_es(p, 0.99)[0] for p in paths.per_trade]
    cache.engine_seconds += time.perf_counter() - engine_started
    worst_at = when(ends[dist.worst_index])
    r = lambda v: round(v, 2)
    return StrategyRiskResponse(
        strategy_id=strategy.id, strategy_name=strategy.name, has_enough_data=True,
        capital_usd=body.capital_usd, horizon_hours=body.horizon_hours, days_used=dist.days,
        period_start=when(ends[0] - body.horizon_hours * 3600), period_end=when(ends[-1]),
        var_95_pct=r(dist.var[0.95]), var_99_pct=r(dist.var[0.99]),
        es_95_pct=r(dist.es[0.95]), es_99_pct=r(dist.es[0.99]),
        worst_pct=r(dist.worst), worst_day_end=worst_at, best_pct=r(dist.best),
        var_99_low_pct=r(min(own_var99)), var_99_high_pct=r(max(own_var99)),
        greeks=[GreeksRead(**{k: round(v, 4) if isinstance(v, float) else v for k, v in vars(g).items()})
                for g in paths.greeks],
        explanation=explain(strategy.name, paths, dist, worst_at, body.capital_usd, body.horizon_hours,
                            body.days, body.stop_loss_pct),
        based_on=paths.based_on, took_ms=_ms(started), engine_ms=cache.engine_seconds * 1000,
    )


@router.post("/portfolio/risk", response_model=PortfolioRiskResponse)
def portfolio_risk(body: PortfolioRiskRequest, db: Session = Depends(get_db)):
    started = time.perf_counter()
    ids = [h.strategy_id for h in body.holdings]
    if len(set(ids)) != len(ids):
        raise HTTPException(status_code=422, detail="Each strategy can appear only once")
    strategies = load_strategies(db, ids)
    missing = [i for i in ids if i not in strategies]
    if missing:
        raise HTTPException(status_code=404, detail=f"Strategies not found: {missing}")

    settings = run_settings(body)
    cache = MarketCache(db, settings.interval)
    assets = set().union(*(strategy_assets(strategies[i], settings) for i in ids))
    ends, moves = load_moves(cache, assets, body.days, body.horizon_hours)

    rows, kept, without = [], [], []
    for h in body.holdings:
        paths = strategy_paths(strategies[h.strategy_id], settings, cache, moves, body.horizon_hours)
        if paths.path is None:
            without.append(h.strategy_id)
            continue
        rows.append(paths.path * h.amount_usd / 100.0)
        kept.append(h)

    total = sum(h.amount_usd for h in body.holdings)
    if not rows:
        return PortfolioRiskResponse(
            has_enough_data=False, total_invested_usd=total, horizon_hours=body.horizon_hours,
            days_used=len(ends), var_95_usd=None, var_99_usd=None, es_95_usd=None, es_99_usd=None,
            var_99_pct=None, standalone_var_99_sum_usd=None, diversification_benefit_pct=None,
            contributions=[], strategies_without_data=without,
            explanation="No number: none of these strategies has enough data.",
            took_ms=_ms(started), engine_ms=cache.engine_seconds * 1000)

    engine_started = time.perf_counter()
    result = risk.portfolio_risk(np.vstack(rows))
    cache.engine_seconds += time.perf_counter() - engine_started
    es99 = result.es[0.99]
    contributions = [
        ContributionRead(
            strategy_id=h.strategy_id, strategy_name=strategies[h.strategy_id].name, amount_usd=h.amount_usd,
            var_99_usd=round(risk.var_es(row, 0.99)[0], 2), es_99_contribution_usd=round(c, 2),
            share_of_es_pct=round(c / es99 * 100, 1) if es99 < 0 else None,
        )
        for h, row, c in zip(kept, rows, result.es_99_contribution)
    ]
    contributions.sort(key=lambda c: c.es_99_contribution_usd)
    benefit = result.diversification_benefit_pct
    invested = sum(h.amount_usd for h in kept)
    text = (f"Replaying {result.days:,} real {body.horizon_hours}-hour moves on these {len(kept)} strategies "
            f"together: on 1 day in 100 the portfolio would lose at least ${abs(min(result.var[0.99], 0)):,.0f} "
            f"of ${invested:,.0f} (VaR 99%), and ${abs(min(es99, 0)):,.0f} on average on those days "
            f"(Expected Shortfall 99%).")
    if benefit is not None:
        text += (f" Their own 1-in-100 losses add up to ${abs(result.standalone_var_99_sum):,.0f}; holding them "
                 f"together it's {benefit:.0f}% less, because their bad days don't all fall together."
                 if benefit > 1 else
                 f" That's about the same as their own 1-in-100 losses added up: their bad days come together.")
    if contributions and es99 < 0:
        top = contributions[0]
        text += (f" On the worst days, {top.strategy_name} accounts for {top.share_of_es_pct:.0f}% of the loss.")
    if without:
        text += f" Left out for lack of data: {len(without)} strateg{'y' if len(without) == 1 else 'ies'}."
    r = lambda v: round(v, 2)
    return PortfolioRiskResponse(
        has_enough_data=True, total_invested_usd=total, horizon_hours=body.horizon_hours, days_used=result.days,
        var_95_usd=r(result.var[0.95]), var_99_usd=r(result.var[0.99]),
        es_95_usd=r(result.es[0.95]), es_99_usd=r(es99),
        var_99_pct=r(result.var[0.99] / invested * 100),
        standalone_var_99_sum_usd=r(result.standalone_var_99_sum),
        diversification_benefit_pct=r(benefit) if benefit is not None else None,
        contributions=contributions, strategies_without_data=without, explanation=text,
        took_ms=_ms(started), engine_ms=cache.engine_seconds * 1000,
    )


def card_read(card: RiskCard) -> RiskCardRead:
    data = {c.name: getattr(card, c.name) for c in RiskCard.__table__.columns}
    return RiskCardRead(**data, strategy_name=card.strategy.name)


@router.get("/risk-cards", response_model=list[RiskCardRead])
def list_risk_cards(db: Session = Depends(get_db)):
    cards = db.scalars(select(RiskCard).options(joinedload(RiskCard.strategy))).all()
    cards = sorted(cards, key=lambda c: (c.es_99_pct is None, float(c.es_99_pct or 0)))
    return [card_read(c) for c in cards]


@router.get("/strategies/{strategy_id}/risk-card", response_model=RiskCardRead)
def read_risk_card(strategy_id: int, db: Session = Depends(get_db)):
    card = db.scalars(select(RiskCard).where(RiskCard.strategy_id == strategy_id)
                      .options(joinedload(RiskCard.strategy))).first()
    if card is None:
        raise HTTPException(status_code=404, detail=f"No risk card for strategy {strategy_id} yet "
                                                    f"(run python -m app.jobs.score_all)")
    return card_read(card)


def _ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 1)
