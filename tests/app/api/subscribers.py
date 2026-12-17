import time

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.api.plans import what_if
from app.api.portfolio import portfolio_crash_test
from app.api.rules import check_rules
from app.database.connection import get_db
from app.database.models import Strategy, Subscriber, Subscription
from app.schemas.crash_test import Holding, PortfolioRequest
from app.schemas.plans import PlanHolding, WhatIfRequest
from app.schemas.rule import RuleCheckRequest
from app.schemas.subscriber import (
    SubscriberCreate, SubscriberRead, SubscriberReport, SubscriberUpdate, SubscriptionCreate,
    SubscriptionRead, SubscriptionUpdate,
)

router = APIRouter(tags=["Subscribers"])


def get_subscriber_or_404(db: Session, subscriber_id: int) -> Subscriber:
    subscriber = db.scalars(
        select(Subscriber).where(Subscriber.id == subscriber_id)
        .options(selectinload(Subscriber.subscriptions).selectinload(Subscription.strategy))
    ).first()
    if subscriber is None:
        raise HTTPException(status_code=404, detail=f"Subscriber {subscriber_id} not found")
    return subscriber


def subscription_read(s: Subscription) -> SubscriptionRead:
    return SubscriptionRead(
        id=s.id, subscriber_id=s.subscriber_id, strategy_id=s.strategy_id, strategy_name=s.strategy.name,
        amount_usd=float(s.amount_usd), stop_loss_pct=float(s.stop_loss_pct) if s.stop_loss_pct is not None else None,
        created_at=s.created_at)


def subscriber_read(s: Subscriber) -> SubscriberRead:
    subs = sorted(s.subscriptions, key=lambda x: x.id)
    return SubscriberRead(id=s.id, name=s.name, note=s.note, created_at=s.created_at,
                          total_usd=float(sum(x.amount_usd for x in subs)),
                          subscriptions=[subscription_read(x) for x in subs])


def commit_or_409(db: Session, message: str) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail=message)


@router.post("/subscribers", response_model=SubscriberRead, status_code=status.HTTP_201_CREATED)
def create_subscriber(data: SubscriberCreate, db: Session = Depends(get_db)):
    subscriber = Subscriber(**data.model_dump())
    db.add(subscriber)
    commit_or_409(db, "A subscriber with this name already exists")
    return subscriber_read(get_subscriber_or_404(db, subscriber.id))


@router.get("/subscribers", response_model=list[SubscriberRead])
def list_subscribers(db: Session = Depends(get_db)):
    rows = db.scalars(select(Subscriber).order_by(Subscriber.id).options(
        selectinload(Subscriber.subscriptions).selectinload(Subscription.strategy))).all()
    return [subscriber_read(s) for s in rows]


@router.get("/subscribers/{subscriber_id}", response_model=SubscriberRead)
def read_subscriber(subscriber_id: int, db: Session = Depends(get_db)):
    return subscriber_read(get_subscriber_or_404(db, subscriber_id))


@router.patch("/subscribers/{subscriber_id}", response_model=SubscriberRead)
def update_subscriber(subscriber_id: int, data: SubscriberUpdate, db: Session = Depends(get_db)):
    subscriber = get_subscriber_or_404(db, subscriber_id)
    changes = data.model_dump(exclude_unset=True)
    if "name" in changes and changes["name"] is None:
        raise HTTPException(status_code=422, detail="'name' cannot be empty")
    for field, value in changes.items():
        setattr(subscriber, field, value)
    commit_or_409(db, "A subscriber with this name already exists")
    return subscriber_read(get_subscriber_or_404(db, subscriber_id))


@router.delete("/subscribers/{subscriber_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_subscriber(subscriber_id: int, db: Session = Depends(get_db)):
    db.delete(get_subscriber_or_404(db, subscriber_id))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/subscribers/{subscriber_id}/subscriptions", response_model=SubscriptionRead,
             status_code=status.HTTP_201_CREATED)
def subscribe(subscriber_id: int, data: SubscriptionCreate, db: Session = Depends(get_db)):
    get_subscriber_or_404(db, subscriber_id)
    if db.get(Strategy, data.strategy_id) is None:
        raise HTTPException(status_code=404, detail=f"Strategy {data.strategy_id} not found")
    subscription = Subscription(subscriber_id=subscriber_id, **data.model_dump())
    db.add(subscription)
    commit_or_409(db, "Already subscribed to this strategy: change the amount with PATCH /subscriptions/{id}")
    db.refresh(subscription)
    return subscription_read(subscription)


def get_subscription_or_404(db: Session, subscription_id: int) -> Subscription:
    subscription = db.get(Subscription, subscription_id)
    if subscription is None:
        raise HTTPException(status_code=404, detail=f"Subscription {subscription_id} not found")
    return subscription


@router.patch("/subscriptions/{subscription_id}", response_model=SubscriptionRead)
def update_subscription(subscription_id: int, data: SubscriptionUpdate, db: Session = Depends(get_db)):
    subscription = get_subscription_or_404(db, subscription_id)
    changes = data.model_dump(exclude_unset=True)
    if "amount_usd" in changes and changes["amount_usd"] is None:
        raise HTTPException(status_code=422, detail="'amount_usd' cannot be empty")
    for field, value in changes.items():
        setattr(subscription, field, value)
    db.commit()
    db.refresh(subscription)
    return subscription_read(subscription)


@router.delete("/subscriptions/{subscription_id}", status_code=status.HTTP_204_NO_CONTENT)
def unsubscribe(subscription_id: int, db: Session = Depends(get_db)):
    db.delete(get_subscription_or_404(db, subscription_id))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/subscribers/{subscriber_id}/report", response_model=SubscriberReport)
def subscriber_report(subscriber_id: int, include_other_strategies: bool = True, max_share_pct: float = 50,
                      db: Session = Depends(get_db)):
    started = time.perf_counter()
    subscriber = get_subscriber_or_404(db, subscriber_id)
    subs = sorted(subscriber.subscriptions, key=lambda x: x.id)
    if not subs:
        raise HTTPException(status_code=422, detail="This subscriber holds no strategies yet")
    if not 0 < max_share_pct <= 100:
        raise HTTPException(status_code=422, detail="max_share_pct must be above 0 and at most 100")
    read = subscriber_read(subscriber)

    crash = portfolio_crash_test(PortfolioRequest(
        holdings=[Holding(strategy_id=s.strategy_id, amount_usd=float(s.amount_usd)) for s in subs]), db)
    worst = next((s for s in crash.scenarios if s.scenario_id == crash.worst_scenario_id), None)
    rules = check_rules(RuleCheckRequest(subscriber_id=subscriber_id), db)
    holdings = [PlanHolding(strategy_id=s.strategy_id, amount_usd=float(s.amount_usd),
                            stop_loss_pct=float(s.stop_loss_pct) if s.stop_loss_pct is not None else None)
                for s in subs]
    plans = what_if(db, holdings, WhatIfRequest(holdings=holdings, max_share_pct=max_share_pct,
                                                include_other_strategies=include_other_strategies))
    return SubscriberReport(
        subscriber=read, fall_together=crash.fall_together, fall_together_total=crash.fall_together_total,
        worst_scenario_name=worst.scenario_name if worst else None,
        worst_scenario_usd=worst.pnl_usd if worst else None,
        rules=rules, what_if=plans, took_ms=round((time.perf_counter() - started) * 1000, 1),
    )
