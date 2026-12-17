from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.connection import engine
from app.database.models import (
    CrashTestResult,
    MarketData,
    Position,
    Scenario,
    Strategy,
)

EXPECTED_TABLES = {
    "strategies",
    "positions",
    "market_data",
    "scenarios",
    "crash_test_results",
}


@pytest.fixture
def session():
    connection = engine.connect()
    transaction = connection.begin()
    db = Session(bind=connection, join_transaction_mode="create_savepoint")
    yield db
    db.close()
    transaction.rollback()
    connection.close()


def make_strategy() -> Strategy:
    return Strategy(
        name="TEST BTC Consistent Strangles",
        provider="Analytical Trader",
        underlying="BTC",
        instrument_type="options",
        style="strangle",
        leverage=Decimal("15"),
        tags=["Options", "Strangle", "Low Volatility"],
        returns_7d_pct=Decimal("8.70"),
        worst_trade_pct=Decimal("-6.5"),
    )


def test_all_five_tables_exist():
    assert EXPECTED_TABLES <= set(inspect(engine).get_table_names())


def test_full_crash_test_flow(session):
    strategy = make_strategy()
    expiry = datetime(2026, 11, 28, 12, tzinfo=timezone.utc)
    strategy.positions = [
        Position(symbol="P-BTC-58600", underlying="BTC", contract_type="put",
                 side="short", strike=Decimal("58600"), expiry=expiry,
                 quantity_lots=Decimal("125")),
        Position(symbol="C-BTC-60400", underlying="BTC", contract_type="call",
                 side="short", strike=Decimal("60400"), expiry=expiry,
                 quantity_lots=Decimal("125")),
    ]
    scenario = Scenario(name="TEST BTC 10% move", kind="fixed",
                        shocks={"BTC": 10.0, "ETH": 12.0})
    result = CrashTestResult(
        strategy=strategy, scenario=scenario,
        loss_pct=Decimal("-60"), loss_low_pct=Decimal("-65"), loss_high_pct=Decimal("-52"),
        near_miss_count=2, near_miss_window_days=30,
        based_on="latest trade: 125 lots, strikes $58,600 and $60,400, held to expiry",
    )
    session.add_all([strategy, scenario, result])
    session.flush()

    saved = session.scalars(
        select(CrashTestResult).where(CrashTestResult.id == result.id)
    ).one()
    assert saved.strategy.name == "TEST BTC Consistent Strangles"
    assert len(saved.strategy.positions) == 2
    assert saved.scenario.shocks["BTC"] == 10.0
    assert saved.loss_pct == Decimal("-60")
    assert saved.has_enough_data is True
    assert saved.calculated_at is not None


def test_market_data_row(session):
    candle = MarketData(symbol="TESTBTCUSD",
                        observed_at=datetime(2026, 11, 20, tzinfo=timezone.utc),
                        close=Decimal("59500.5"))
    session.add(candle)
    session.flush()
    session.refresh(candle)
    assert candle.id is not None
    assert candle.interval == "1h"
    assert candle.source == "delta"


def test_same_candle_cannot_be_stored_twice(session):
    when = datetime(2026, 11, 20, tzinfo=timezone.utc)
    session.add(MarketData(symbol="TESTBTCUSD", observed_at=when, interval="1h",
                           close=Decimal("1")))
    session.flush()
    session.add(MarketData(symbol="TESTBTCUSD", observed_at=when, interval="1h",
                           close=Decimal("2")))
    with pytest.raises(IntegrityError):
        session.flush()


def test_rejects_bad_values(session):
    position = Position(symbol="X", underlying="BTC", contract_type="swap",
                        side="short", quantity_lots=Decimal("1"))
    make_strategy().positions.append(position)
    session.add(position)
    with pytest.raises(IntegrityError):
        session.flush()
