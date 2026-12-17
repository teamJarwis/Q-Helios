from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.database.models import Position, Strategy
from app.schemas.position import (
    ContractType,
    PositionCreate,
    PositionRead,
    PositionSource,
    PositionUpdate,
    check_position_rules,
)

router = APIRouter(tags=["Positions"])

REQUIRED_FIELDS = {"symbol", "underlying", "contract_type", "side", "quantity_lots", "source"}


def get_position_or_404(db: Session, position_id: int) -> Position:
    position = db.get(Position, position_id)
    if position is None:
        raise HTTPException(status_code=404, detail=f"Position {position_id} not found")
    return position


def ensure_strategy_exists(db: Session, strategy_id: int) -> None:
    if db.get(Strategy, strategy_id) is None:
        raise HTTPException(status_code=404, detail=f"Strategy {strategy_id} not found")


@router.post(
    "/strategies/{strategy_id}/positions",
    response_model=PositionRead,
    status_code=status.HTTP_201_CREATED,
)
def create_position(strategy_id: int, data: PositionCreate, db: Session = Depends(get_db)):
    ensure_strategy_exists(db, strategy_id)
    position = Position(strategy_id=strategy_id, **data.model_dump())
    db.add(position)
    db.commit()
    db.refresh(position)
    return position


@router.get("/strategies/{strategy_id}/positions", response_model=list[PositionRead])
def list_positions(
    strategy_id: int,
    open_only: bool = Query(default=False, description="Only positions not closed yet"),
    contract_type: ContractType | None = None,
    source: PositionSource | None = None,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    ensure_strategy_exists(db, strategy_id)
    query = (
        select(Position)
        .where(Position.strategy_id == strategy_id)
        .order_by(Position.opened_at.desc().nulls_last(), Position.id)
    )
    if open_only:
        query = query.where(Position.closed_at.is_(None))
    if contract_type:
        query = query.where(Position.contract_type == contract_type)
    if source:
        query = query.where(Position.source == source)
    return db.scalars(query.offset(skip).limit(limit)).all()


@router.get("/positions/{position_id}", response_model=PositionRead)
def read_position(position_id: int, db: Session = Depends(get_db)):
    return get_position_or_404(db, position_id)


@router.patch("/positions/{position_id}", response_model=PositionRead)
def update_position(position_id: int, data: PositionUpdate, db: Session = Depends(get_db)):
    position = get_position_or_404(db, position_id)
    changes = data.model_dump(exclude_unset=True)

    for field, value in changes.items():
        if value is None and field in REQUIRED_FIELDS:
            raise HTTPException(status_code=422, detail=f"'{field}' cannot be empty")

    try:
        check_position_rules(
            changes.get("contract_type", position.contract_type),
            changes.get("strike", position.strike),
            changes.get("opened_at", position.opened_at),
            changes.get("closed_at", position.closed_at),
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))

    for field, value in changes.items():
        setattr(position, field, value)
    db.commit()
    db.refresh(position)
    return position


@router.delete("/positions/{position_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_position(position_id: int, db: Session = Depends(get_db)):
    position = get_position_or_404(db, position_id)
    db.delete(position)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
