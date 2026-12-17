from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.database.models import Scenario
from app.schemas.scenario import (
    ScenarioCreate,
    ScenarioKind,
    ScenarioRead,
    ScenarioUpdate,
    check_scenario_rules,
)

router = APIRouter(prefix="/scenarios", tags=["Scenarios"])

REQUIRED_FIELDS = {"name", "kind", "shocks", "horizon_hours"}

STANDARD_SCENARIOS = [
    {
        "name": f"{asset} {'+' if move > 0 else '−'}{abs(move)}% in a day",
        "description": f"{asset} moves {move:+}% within 24 hours.",
        "kind": "fixed",
        "shocks": {asset: move},
        "horizon_hours": 24,
    }
    for asset in ("BTC", "ETH", "XRP", "SOL", "XAUT")
    for move in (5, -5, 10, -10)
]


def get_scenario_or_404(db: Session, scenario_id: int) -> Scenario:
    scenario = db.get(Scenario, scenario_id)
    if scenario is None:
        raise HTTPException(status_code=404, detail=f"Scenario {scenario_id} not found")
    return scenario


def save_or_409(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="A scenario with this name already exists")


@router.post("", response_model=ScenarioRead, status_code=status.HTTP_201_CREATED)
def create_scenario(data: ScenarioCreate, db: Session = Depends(get_db)):
    scenario = Scenario(**data.model_dump())
    db.add(scenario)
    save_or_409(db)
    db.refresh(scenario)
    return scenario


@router.post("/standard", response_model=list[ScenarioRead])
def create_standard_scenarios(db: Session = Depends(get_db)):
    names = [s["name"] for s in STANDARD_SCENARIOS]
    existing = set(db.scalars(select(Scenario.name).where(Scenario.name.in_(names))))
    for data in STANDARD_SCENARIOS:
        if data["name"] not in existing:
            db.add(Scenario(**ScenarioCreate(**data).model_dump()))
    db.commit()
    return db.scalars(
        select(Scenario).where(Scenario.name.in_(names)).order_by(Scenario.id)
    ).all()


@router.get("", response_model=list[ScenarioRead])
def list_scenarios(
    kind: ScenarioKind | None = None,
    asset: str | None = Query(default=None, description="Only scenarios that move this asset, e.g. BTC"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    query = select(Scenario).order_by(Scenario.id)
    if kind:
        query = query.where(Scenario.kind == kind)
    if asset:
        query = query.where(Scenario.shocks.has_key(asset.strip().upper()))
    return db.scalars(query.offset(skip).limit(limit)).all()


@router.get("/{scenario_id}", response_model=ScenarioRead)
def read_scenario(scenario_id: int, db: Session = Depends(get_db)):
    return get_scenario_or_404(db, scenario_id)


@router.patch("/{scenario_id}", response_model=ScenarioRead)
def update_scenario(scenario_id: int, data: ScenarioUpdate, db: Session = Depends(get_db)):
    scenario = get_scenario_or_404(db, scenario_id)
    changes = data.model_dump(exclude_unset=True)

    for field, value in changes.items():
        if value is None and field in REQUIRED_FIELDS:
            raise HTTPException(status_code=422, detail=f"'{field}' cannot be empty")

    try:
        check_scenario_rules(
            changes.get("kind", scenario.kind),
            changes.get("historical_date", scenario.historical_date),
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))

    for field, value in changes.items():
        setattr(scenario, field, value)
    save_or_409(db)
    db.refresh(scenario)
    return scenario


@router.delete("/{scenario_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_scenario(scenario_id: int, db: Session = Depends(get_db)):
    scenario = get_scenario_or_404(db, scenario_id)
    db.delete(scenario)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
