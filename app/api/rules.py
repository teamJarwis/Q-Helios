from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.database.connection import get_db
from app.database.models import CrashTestResult, RiskCard, Rule, Scenario, Strategy, Subscriber
from app.engines import rules as rule_engine
from app.schemas.rule import (
    RuleCheckRead,
    RuleCheckRequest,
    RuleCheckResponse,
    RuleCreate,
    RuleRead,
    RuleUpdate,
    check_rule_rules,
)

router = APIRouter(prefix="/rules", tags=["Rules"])

REQUIRED_FIELDS = {"name", "metric", "threshold", "action", "enabled"}


def get_rule_or_404(db: Session, rule_id: int) -> Rule:
    rule = db.get(Rule, rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail=f"Rule {rule_id} not found")
    return rule


def check_links(db: Session, strategy_id: int | None, scenario_id: int | None,
                subscriber_id: int | None = None) -> None:
    if subscriber_id is not None and db.get(Subscriber, subscriber_id) is None:
        raise HTTPException(status_code=404, detail=f"Subscriber {subscriber_id} not found")
    if strategy_id is not None and db.get(Strategy, strategy_id) is None:
        raise HTTPException(status_code=404, detail=f"Strategy {strategy_id} not found")
    if scenario_id is not None and db.get(Scenario, scenario_id) is None:
        raise HTTPException(status_code=404, detail=f"Scenario {scenario_id} not found")


def save_or_409(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="A rule with this name already exists")


@router.post("", response_model=RuleRead, status_code=status.HTTP_201_CREATED)
def create_rule(data: RuleCreate, db: Session = Depends(get_db)):
    check_links(db, data.strategy_id, data.scenario_id, data.subscriber_id)
    rule = Rule(**data.model_dump())
    db.add(rule)
    save_or_409(db)
    db.refresh(rule)
    return rule


@router.get("", response_model=list[RuleRead])
def list_rules(strategy_id: int | None = None, enabled: bool | None = None, db: Session = Depends(get_db)):
    query = select(Rule).order_by(Rule.id)
    if strategy_id is not None:
        query = query.where(Rule.strategy_id == strategy_id)
    if enabled is not None:
        query = query.where(Rule.enabled == enabled)
    return db.scalars(query).all()


def latest_outcomes(db: Session, strategy_id: int | None, scenario_id: int | None) -> list[dict]:
    latest = select(CrashTestResult).ext(
        distinct_on(CrashTestResult.strategy_id, CrashTestResult.scenario_id)
    ).order_by(CrashTestResult.strategy_id, CrashTestResult.scenario_id,
               CrashTestResult.calculated_at.desc(), CrashTestResult.id.desc())
    cards = select(RiskCard).options(joinedload(RiskCard.strategy))
    if strategy_id is not None:
        latest = latest.where(CrashTestResult.strategy_id == strategy_id)
        cards = cards.where(RiskCard.strategy_id == strategy_id)
    if scenario_id is not None:
        latest = latest.where(CrashTestResult.scenario_id == scenario_id)
    found: dict[tuple, dict] = {}
    for r in db.scalars(latest).all():
        found[(r.strategy_id, r.scenario_id)] = dict(
            strategy_id=r.strategy_id, strategy_name=r.strategy.name, scenario_id=r.scenario_id,
            scenario_name=r.scenario.name, has_enough_data=r.has_enough_data,
            loss_pct=float(r.loss_pct) if r.loss_pct is not None else None,
            near_miss_count=r.near_miss_count, at=r.calculated_at)
    for card in db.scalars(cards).all():
        for line in card.crash:
            if scenario_id is not None and line["scenario_id"] != scenario_id:
                continue
            key = (card.strategy_id, line["scenario_id"])
            if key not in found or found[key]["at"] < card.calculated_at:
                found[key] = dict(strategy_id=card.strategy_id, strategy_name=card.strategy.name,
                                  scenario_id=line["scenario_id"], scenario_name=line["scenario_name"],
                                  has_enough_data=line["has_enough_data"], loss_pct=line["loss_pct"],
                                  near_miss_count=line["near_miss_count"], at=card.calculated_at)
    return sorted(found.values(), key=lambda o: (o["strategy_id"], o["scenario_id"]))


@router.post("/check", response_model=RuleCheckResponse)
def check_rules(body: RuleCheckRequest | None = None, db: Session = Depends(get_db)):
    query = select(Rule).order_by(Rule.id)
    if body and body.rule_ids:
        query = query.where(Rule.id.in_(body.rule_ids))
    else:
        query = query.where(Rule.enabled.is_(True))
    held: set[int] | None = None
    if body and body.subscriber_id is not None:
        subscriber = db.get(Subscriber, body.subscriber_id)
        if subscriber is None:
            raise HTTPException(status_code=404, detail=f"Subscriber {body.subscriber_id} not found")
        query = query.where(or_(Rule.subscriber_id == body.subscriber_id, Rule.subscriber_id.is_(None)))
        held = {s.strategy_id for s in subscriber.subscriptions}
    rules = db.scalars(query).all()

    results: list[RuleCheckRead] = []
    not_tested: list[str] = []
    for rule in rules:
        found = [o for o in latest_outcomes(db, rule.strategy_id, rule.scenario_id)
                 if held is None or o["strategy_id"] in held]
        if not found:
            not_tested.append(f"'{rule.name}': no crash test results yet for what it watches "
                              f"(run POST /strategies/{{id}}/crash-test or python -m app.jobs.score_all).")
            continue
        for o in found:
            outcome = rule_engine.check(
                rule_name=rule.name, metric=rule.metric, threshold=float(rule.threshold),
                action=rule.action,
                stop_loss_pct=float(rule.stop_loss_pct) if rule.stop_loss_pct is not None else None,
                strategy_name=o["strategy_name"], scenario_name=o["scenario_name"],
                has_enough_data=o["has_enough_data"], loss_pct=o["loss_pct"],
                near_miss_count=o["near_miss_count"],
            )
            results.append(RuleCheckRead(
                rule_id=rule.id, rule_name=rule.name,
                strategy_id=o["strategy_id"], strategy_name=o["strategy_name"],
                scenario_id=o["scenario_id"], scenario_name=o["scenario_name"],
                status=outcome.status,
                value=round(outcome.value, 2) if outcome.value is not None else None,
                loss_with_stop_pct=(round(outcome.loss_with_stop_pct, 2)
                                    if outcome.loss_with_stop_pct is not None else None),
                message=outcome.message, slider_pct=outcome.slider_pct,
            ))
    results.sort(key=lambda r: r.status != "triggered")
    return RuleCheckResponse(
        checked=len(results), triggered=sum(r.status == "triggered" for r in results),
        results=results, not_tested=not_tested,
    )


@router.get("/{rule_id}", response_model=RuleRead)
def read_rule(rule_id: int, db: Session = Depends(get_db)):
    return get_rule_or_404(db, rule_id)


@router.patch("/{rule_id}", response_model=RuleRead)
def update_rule(rule_id: int, data: RuleUpdate, db: Session = Depends(get_db)):
    rule = get_rule_or_404(db, rule_id)
    changes = data.model_dump(exclude_unset=True)
    for field, value in changes.items():
        if value is None and field in REQUIRED_FIELDS:
            raise HTTPException(status_code=422, detail=f"'{field}' cannot be empty")

    merged = {f: changes.get(f, getattr(rule, f)) for f in
              ("metric", "threshold", "scenario_id", "action", "stop_loss_pct", "strategy_id")}
    if changes.get("action") == "alert" and "stop_loss_pct" not in changes:
        merged["stop_loss_pct"] = changes["stop_loss_pct"] = None
    try:
        check_rule_rules(merged["metric"], float(merged["threshold"]), merged["scenario_id"],
                         merged["action"],
                         float(merged["stop_loss_pct"]) if merged["stop_loss_pct"] is not None else None)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))
    check_links(db, changes.get("strategy_id"), changes.get("scenario_id"), changes.get("subscriber_id"))

    for field, value in changes.items():
        setattr(rule, field, value)
    save_or_409(db)
    db.refresh(rule)
    return rule


@router.delete("/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_rule(rule_id: int, db: Session = Depends(get_db)):
    db.delete(get_rule_or_404(db, rule_id))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
