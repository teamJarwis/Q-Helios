from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.candles import upsert_candles
from app.database.connection import get_db
from app.database.models import MarketData
from app.engines.runner import forget_prices
from app.schemas.market_data import (
    BulkResult,
    CandleBulkCreate,
    CandleCreate,
    CandleRead,
    Interval,
    SymbolSummary,
)

router = APIRouter(prefix="/market-data", tags=["Market data"])


@router.post("", response_model=CandleRead, status_code=status.HTTP_201_CREATED)
def create_candle(data: CandleCreate, db: Session = Depends(get_db)):
    candle = MarketData(**data.model_dump())
    db.add(candle)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="This candle already exists (same symbol, interval and time). "
                   "Use /market-data/bulk to update it.",
        )
    db.refresh(candle)
    forget_prices()
    return candle


@router.post("/bulk", response_model=BulkResult)
def bulk_upsert(data: CandleBulkCreate, db: Session = Depends(get_db)):
    saved = upsert_candles(db, [c.model_dump() for c in data.candles])
    return BulkResult(received=len(data.candles), saved=saved)


@router.get("", response_model=list[CandleRead])
def list_candles(
    symbol: str,
    interval: Interval = "1h",
    start: datetime | None = None,
    end: datetime | None = None,
    limit: int = Query(default=500, ge=1, le=5000),
    days: int | None = Query(default=None, ge=1, le=400, description="Only the last N days (instead of start)"),
    db: Session = Depends(get_db),
):
    if days and not start:
        start = datetime.now(timezone.utc) - timedelta(days=days)
    query = (
        select(MarketData)
        .where(MarketData.symbol == symbol.strip().upper(), MarketData.interval == interval)
        .order_by(MarketData.observed_at)
    )
    if start:
        query = query.where(MarketData.observed_at >= start)
    if end:
        query = query.where(MarketData.observed_at <= end)
    return db.scalars(query.limit(limit)).all()


@router.get("/latest", response_model=CandleRead)
def latest_candle(symbol: str, interval: Interval = "1h", db: Session = Depends(get_db)):
    candle = db.scalars(
        select(MarketData)
        .where(MarketData.symbol == symbol.strip().upper(), MarketData.interval == interval)
        .order_by(MarketData.observed_at.desc())
        .limit(1)
    ).first()
    if candle is None:
        raise HTTPException(status_code=404, detail=f"No {interval} candles for {symbol.upper()}")
    return candle


@router.get("/symbols", response_model=list[SymbolSummary])
def list_symbols(db: Session = Depends(get_db)):
    rows = db.execute(
        select(
            MarketData.symbol,
            MarketData.interval,
            func.count(),
            func.min(MarketData.observed_at),
            func.max(MarketData.observed_at),
        )
        .group_by(MarketData.symbol, MarketData.interval)
        .order_by(MarketData.symbol, MarketData.interval)
    ).all()
    return [
        SymbolSummary(symbol=s, interval=i, candles=n, first=first, last=last)
        for s, i, n, first, last in rows
    ]


@router.delete("/{candle_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_candle(candle_id: int, db: Session = Depends(get_db)):
    candle = db.get(MarketData, candle_id)
    if candle is None:
        raise HTTPException(status_code=404, detail=f"Candle {candle_id} not found")
    db.delete(candle)
    db.commit()
    forget_prices()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
