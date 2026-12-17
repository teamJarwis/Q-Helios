from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.database.models import Strategy
from app.schemas.strategy import (
    InstrumentType,
    StrategyCreate,
    StrategyRead,
    StrategyUpdate,
)

router = APIRouter(prefix="/strategies", tags=["Strategies"])


def get_strategy_or_404(db: Session, strategy_id: int) -> Strategy:
    strategy = db.get(Strategy, strategy_id)
    if strategy is None:
        raise HTTPException(status_code=404, detail=f"Strategy {strategy_id} not found")
    return strategy


def save_or_409(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="A strategy with this name already exists"
        )


@router.post("", response_model=StrategyRead, status_code=status.HTTP_201_CREATED)
def create_strategy(data: StrategyCreate, db: Session = Depends(get_db)):
    strategy = Strategy(**data.model_dump())
    db.add(strategy)
    save_or_409(db)
    db.refresh(strategy)
    return strategy


@router.get("", response_model=list[StrategyRead])
def list_strategies(
    underlying: str | None = None,
    instrument_type: InstrumentType | None = None,
    skip: int = Query(default=0, ge=0, description="How many to skip (for paging)"),
    limit: int = Query(default=50, ge=1, le=200, description="Most to return"),
    db: Session = Depends(get_db),
):
    query = select(Strategy).order_by(Strategy.id)
    if underlying:
        query = query.where(Strategy.underlying == underlying)
    if instrument_type:
        query = query.where(Strategy.instrument_type == instrument_type)
    return db.scalars(query.offset(skip).limit(limit)).all()


@router.get("/{strategy_id}", response_model=StrategyRead)
def read_strategy(strategy_id: int, db: Session = Depends(get_db)):
    return get_strategy_or_404(db, strategy_id)


@router.patch("/{strategy_id}", response_model=StrategyRead)
def update_strategy(strategy_id: int, data: StrategyUpdate, db: Session = Depends(get_db)):
    strategy = get_strategy_or_404(db, strategy_id)
    for field, value in data.model_dump(exclude_unset=True).items():
        if value is None and field in {"name", "provider", "underlying", "instrument_type", "tags"}:
            raise HTTPException(status_code=422, detail=f"'{field}' cannot be empty")
        setattr(strategy, field, value)
    save_or_409(db)
    db.refresh(strategy)
    return strategy


@router.delete("/{strategy_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_strategy(strategy_id: int, db: Session = Depends(get_db)):
    strategy = get_strategy_or_404(db, strategy_id)
    db.delete(strategy)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
