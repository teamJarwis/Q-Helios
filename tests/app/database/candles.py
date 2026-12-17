from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.database.models import MarketData

PRICE_FIELDS = ["open", "high", "low", "close", "volume", "source"]
KEEP_IF_MISSING = ["implied_volatility"]
BATCH_SIZE = 5000


def upsert_candles(db: Session, candles: list[dict]) -> int:
    unique = list({(c["symbol"], c["interval"], c["observed_at"]): c for c in candles}.values())
    for i in range(0, len(unique), BATCH_SIZE):
        statement = insert(MarketData).values(unique[i:i + BATCH_SIZE])
        updates = {field: statement.excluded[field] for field in PRICE_FIELDS}
        for field in KEEP_IF_MISSING:
            updates[field] = func.coalesce(statement.excluded[field], getattr(MarketData, field))
        statement = statement.on_conflict_do_update(
            constraint="uq_market_data_candle",
            set_=updates,
        )
        db.execute(statement)
    db.commit()
    from app.engines.runner import forget_prices
    forget_prices()
    return len(unique)
