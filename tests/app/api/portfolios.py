import time

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.api.plans import what_if
from app.api.portfolio import portfolio_crash_test
from app.api.risk import portfolio_risk
from app.database.connection import get_db
from app.database.models import Portfolio, PortfolioHolding, Strategy
from app.engines import builder
from app.engines.risk_runner import holdings_paths, leaning_side, past_monthly_return
from app.engines.runner import MarketCache, RunSettings, load_strategies
from app.schemas.crash_test import Holding, PortfolioRequest
from app.schemas.plans import PlanHolding, WhatIfRequest
from app.schemas.portfolios import (
    BuilderPoint, BuilderRequest, BuilderResponse, PastReturn, PortfolioAnalysis, PortfolioCreate,
    PortfolioHoldingRead, PortfolioRead, PortfolioUpdate,
)
from app.schemas.risk import PortfolioRiskRequest

router = APIRouter(tags=["Portfolios"])



def get_portfolio_or_404(db: Session, portfolio_id: int) -> Portfolio:
    portfolio = db.scalars(select(Portfolio).where(Portfolio.id == portfolio_id)
                           .options(selectinload(Portfolio.holdings).selectinload(PortfolioHolding.strategy))).first()
    if portfolio is None:
        raise HTTPException(status_code=404, detail=f"Portfolio {portfolio_id} not found")
    return portfolio


def portfolio_read(p: Portfolio) -> PortfolioRead:
    holdings = [PortfolioHoldingRead(strategy_id=h.strategy_id, strategy_name=h.strategy.name, amount_usd=float(h.amount_usd),
                                     stop_loss_pct=float(h.stop_loss_pct) if h.stop_loss_pct is not None else None)
                for h in p.holdings]
    return PortfolioRead(id=p.id, name=p.name, note=p.note, total_usd=round(sum(h.amount_usd for h in holdings), 2),
                         holdings=holdings, created_at=p.created_at, updated_at=p.updated_at)


def check_strategies_exist(db: Session, holdings: list[PlanHolding]) -> None:
    ids = [h.strategy_id for h in holdings]
    found = set(db.scalars(select(Strategy.id).where(Strategy.id.in_(ids))).all())
    missing = [i for i in ids if i not in found]
    if missing:
        raise HTTPException(status_code=404, detail=f"Strategies not found: {missing}")


def commit_or_409(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="A portfolio with this name already exists")


@router.post("/portfolios", response_model=PortfolioRead, status_code=status.HTTP_201_CREATED)
def create_portfolio(data: PortfolioCreate, db: Session = Depends(get_db)):
    check_strategies_exist(db, data.holdings)
    portfolio = Portfolio(name=data.name, note=data.note,
                          holdings=[PortfolioHolding(**h.model_dump()) for h in data.holdings])
    db.add(portfolio)
    commit_or_409(db)
    return portfolio_read(get_portfolio_or_404(db, portfolio.id))


@router.get("/portfolios", response_model=list[PortfolioRead])
def list_portfolios(db: Session = Depends(get_db)):
    rows = db.scalars(select(Portfolio).order_by(Portfolio.id)
                      .options(selectinload(Portfolio.holdings).selectinload(PortfolioHolding.strategy))).all()
    return [portfolio_read(p) for p in rows]


@router.get("/portfolios/{portfolio_id}", response_model=PortfolioRead)
def read_portfolio(portfolio_id: int, db: Session = Depends(get_db)):
    return portfolio_read(get_portfolio_or_404(db, portfolio_id))


@router.patch("/portfolios/{portfolio_id}", response_model=PortfolioRead)
def update_portfolio(portfolio_id: int, data: PortfolioUpdate, db: Session = Depends(get_db)):
    portfolio = get_portfolio_or_404(db, portfolio_id)
    changes = data.model_dump(exclude_unset=True)
    for field in ("name", "holdings"):
        if field in changes and changes[field] is None:
            raise HTTPException(status_code=422, detail=f"'{field}' cannot be empty")
    if "holdings" in changes:
        check_strategies_exist(db, data.holdings)
        portfolio.holdings.clear()
        db.flush()
        portfolio.holdings.extend(PortfolioHolding(**h.model_dump()) for h in data.holdings)
    for field in ("name", "note"):
        if field in changes:
            setattr(portfolio, field, changes[field])
    commit_or_409(db)
    db.expire_all()
    return portfolio_read(get_portfolio_or_404(db, portfolio_id))


@router.delete("/portfolios/{portfolio_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_portfolio(portfolio_id: int, db: Session = Depends(get_db)):
    db.delete(get_portfolio_or_404(db, portfolio_id))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/portfolios/{portfolio_id}/analysis", response_model=PortfolioAnalysis)
def analyse_portfolio(portfolio_id: int, include_other_strategies: bool = True, max_share_pct: float = 50,
                      db: Session = Depends(get_db)):
    started = time.perf_counter()
    if not 0 < max_share_pct <= 100:
        raise HTTPException(status_code=422, detail="max_share_pct must be above 0 and at most 100")
    read = portfolio_read(get_portfolio_or_404(db, portfolio_id))
    plain = [Holding(strategy_id=h.strategy_id, amount_usd=h.amount_usd) for h in read.holdings]
    with_stops = [PlanHolding(strategy_id=h.strategy_id, amount_usd=h.amount_usd, stop_loss_pct=h.stop_loss_pct)
                  for h in read.holdings]
    crash = portfolio_crash_test(PortfolioRequest(holdings=plain), db)
    risk_result = portfolio_risk(PortfolioRiskRequest(holdings=plain), db)
    plans = what_if(db, with_stops, WhatIfRequest(holdings=with_stops, max_share_pct=max_share_pct,
                                                  include_other_strategies=include_other_strategies))
    strategies = load_strategies(db, [h.strategy_id for h in read.holdings])
    past = []
    for h in read.holdings:
        ret, n = past_monthly_return(strategies[h.strategy_id])
        past.append(PastReturn(strategy_id=h.strategy_id, strategy_name=h.strategy_name,
                               past_return_30d_pct=round(ret, 3) if ret is not None else None, trades=n))
    known = [(h, p) for h, p in zip(read.holdings, past) if p.past_return_30d_pct is not None]
    past_usd = round(sum(h.amount_usd * p.past_return_30d_pct / 100 for h, p in known), 2) if len(known) == len(past) else None
    return PortfolioAnalysis(portfolio=read, crash=crash, risk=risk_result, what_if=plans, past_returns=past,
                             past_return_30d_usd=past_usd, took_ms=round((time.perf_counter() - started) * 1000, 1))



@router.post("/portfolio/builder", response_model=BuilderResponse)
def build_portfolio(body: BuilderRequest, db: Session = Depends(get_db)):
    started = time.perf_counter()
    ids = body.strategy_ids or list(db.scalars(select(Strategy.id).order_by(Strategy.id)).all())
    strategies = load_strategies(db, ids)
    missing = [i for i in ids if i not in strategies]
    if missing:
        raise HTTPException(status_code=404, detail=f"Strategies not found: {missing}")
    ordered = [strategies[i] for i in ids]

    settings = RunSettings()
    cache = MarketCache(db, settings.interval)
    cache.preload({p.underlying for s in ordered for p in s.positions} | {s.underlying for s in ordered})
    kept, matrix, days, left_out = holdings_paths(ordered, settings, cache, body.days, body.horizon_hours)
    left_out = {i: str(reason) for i, reason in left_out.items()}

    pool, rows, mus, used = [], [], [], []
    for k, s in enumerate(kept):
        ret, n = past_monthly_return(s)
        if ret is None:
            left_out[s.id] = f"No number for its past return: only {n} trade{'s' if n != 1 else ''} closed in the last 90 days."
            continue
        pool.append(s); rows.append(matrix[k]); mus.append(ret)
        used.append(PastReturn(strategy_id=s.id, strategy_name=s.name, past_return_30d_pct=round(ret, 3), trades=n))

    def no_number(text: str) -> BuilderResponse:
        return BuilderResponse(has_enough_data=False, budget_usd=body.budget_usd, points=[], best_within_limit=None,
                               strategies_used=used, left_out=left_out, days_used=days, explanation=text,
                               took_ms=round((time.perf_counter() - started) * 1000, 1))

    cap = body.budget_usd * body.max_share_pct / 100
    if not pool:
        return no_number("No number: none of these strategies has enough data (risk paths and past returns).")
    if cap * len(pool) < body.budget_usd - 1e-9:
        return no_number(f"With at most {body.max_share_pct:g}% in one strategy, {len(pool)} strateg"
                         f"{'y' if len(pool) == 1 else 'ies'} can't hold the whole budget. Raise the limit or add strategies.")

    raw = np.vstack(rows)
    if body.stop_loss_pct:
        raw = np.maximum(raw, -body.stop_loss_pct)
    mu = np.array(mus)
    curve = builder.frontier(raw, mu, body.budget_usd, cap, body.points)
    guessed = {s.id: side for s in pool if (side := leaning_side(s))}

    def point(p: builder.Point, label: str) -> BuilderPoint:
        hold = [PortfolioHoldingRead(strategy_id=s.id, strategy_name=s.name, amount_usd=round(float(a), 2),
                                     stop_loss_pct=body.stop_loss_pct)
                for s, a in sorted(zip(pool, p.amounts), key=lambda x: -x[1]) if a > 0]
        notes = []
        if {guessed[h.strategy_id] for h in hold if h.strategy_id in guessed} == {"long", "short"}:
            notes.append("This mix leans on its strategies going different ways: some are going long (by the position model's "
                         "guess or their recent trades) and others short. If they switch sides, much of the protection goes.")
        if body.stop_loss_pct:
            notes.append("A very fast move can jump past a stop, so real losses can be a bit bigger.")
        within = None if body.max_loss_99_usd is None else -p.es_99_usd <= body.max_loss_99_usd * 1.01 + 0.5
        return BuilderPoint(label=label, holdings=hold, var_99_usd=p.var_99_usd, es_99_usd=p.es_99_usd,
                            past_return_30d_usd=p.past_return_usd, past_return_30d_pct=p.past_return_pct,
                            within_limit=within, notes=notes)

    def loss_words(es_99_usd: float) -> str:
        loss = abs(min(es_99_usd, 0))
        if loss == 0:
            return "nothing"
        return "less than $1" if loss < 1 else f"${loss:,.0f}"

    labels = ["Lowest risk"] + [f"Trade-off {k}" for k in range(1, len(curve) - 1)] + ["Highest past return"]
    points = [point(p, labels[k] if len(curve) > 1 else "The only mix") for k, p in enumerate(curve)]

    best = None
    text = (f"Measured on {days:,} real {body.horizon_hours}-hour moves and {len(pool)} strategies' real results on Delta. "
            f"Each point is the mix that earned most in the past for its level of risk (ES 99: the average loss on the "
            f"worst 1 day in 100). The least risky mix loses {loss_words(curve[0].es_99_usd)} on such a day; "
            f"the highest past return is ${curve[-1].past_return_usd:,.0f} per 30 days for "
            f"{loss_words(curve[-1].es_99_usd)} of risk.")
    if body.max_loss_99_usd is not None:
        w = builder.max_return_weights(raw, mu, body.budget_usd, cap, body.max_loss_99_usd)
        if w is None:
            text += (f" No mix keeps the worst-day loss under your ${body.max_loss_99_usd:,.0f}: the least risky one loses "
                     f"{loss_words(curve[0].es_99_usd)}.")
        else:
            best = point(builder.measure(raw, mu, w), f"Highest past return within your ${body.max_loss_99_usd:,.0f} limit")
            text += (f" Inside your ${body.max_loss_99_usd:,.0f} limit, the highest past return is "
                     f"${best.past_return_30d_usd:,.0f} per 30 days.")
    text += " Past returns are not a forecast, and these are options, not advice: the choice is yours."
    return BuilderResponse(has_enough_data=True, budget_usd=body.budget_usd, points=points, best_within_limit=best,
                           strategies_used=used, left_out=left_out, days_used=days, explanation=text,
                           took_ms=round((time.perf_counter() - started) * 1000, 1))
