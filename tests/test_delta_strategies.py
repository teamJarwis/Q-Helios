<<<<<<< HEAD
from datetime import datetime, timezone
from decimal import Decimal

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.data_sources.delta_strategies import (
    build_rows, fetch_all, save, symbol_info, trade_to_positions, write_csvs,
)
from app.database.connection import engine
from app.database.models import Position, Strategy


def fill(symbol, side, size, price, at):
    return {"product_symbol": symbol, "side": side, "size": str(size), "price": str(price),
            "created_at": at, "contract_value": "0.001"}


STRANGLE = {"trade_id": 63, "roi": "3.15", "fills": [
    fill("P-BTC-58600-281126", "buy", 125, 0, "2026-11-28T12:00:00Z"),
    fill("C-BTC-60400-281126", "buy", 125, 0, "2026-11-28T12:00:00Z"),
    fill("P-BTC-58600-281126", "sell", 125, 142, "2026-11-27T18:00:00Z"),
    fill("C-BTC-60400-281126", "sell", 125, 120.5, "2026-11-27T18:00:00Z"),
]}
OPEN_FUTURE = {"trade_id": 7, "roi": None, "fills": [
    fill("XRPUSD", "buy", 100, 0.80, "2026-12-08T10:00:00Z"),
    fill("XRPUSD", "buy", 300, 0.84, "2026-12-08T11:00:00Z"),
]}


def test_symbol_info():
    call = symbol_info("C-BTC-60400-281126")
    assert call == {"contract_type": "call", "underlying": "BTC", "strike": Decimal("60400"),
                    "expiry": datetime(2026, 11, 28, 12, tzinfo=timezone.utc)}
    assert symbol_info("P-ETH-1530-051226")["contract_type"] == "put"
    assert symbol_info("XAUTUSD") == {"contract_type": "future", "underlying": "XAUT",
                                      "strike": None, "expiry": None}


def test_strangle_becomes_two_short_legs():
    legs = {p["symbol"]: p for p in trade_to_positions(STRANGLE)}
    put = legs["P-BTC-58600-281126"]
    assert put["side"] == "short" and put["quantity_lots"] == 125
    assert put["entry_price"] == 142 and put["strike"] == 58600
    assert put["opened_at"] == datetime(2026, 11, 27, 18, tzinfo=timezone.utc)
    assert put["closed_at"] == datetime(2026, 11, 28, 12, tzinfo=timezone.utc)
    assert put["pnl_pct"] == Decimal("3.15")
    assert legs["C-BTC-60400-281126"]["entry_price"] == Decimal("120.5")


def test_open_future_averages_entry_and_stays_open():
    (leg,) = trade_to_positions(OPEN_FUTURE)
    assert leg["side"] == "long" and leg["contract_type"] == "future"
    assert leg["quantity_lots"] == 400
    assert leg["entry_price"] == Decimal("0.83")
    assert leg["closed_at"] is None and leg["pnl_pct"] is None


def fake_delta():
    strategies = [
        {"id": 1, "name": "TEST QH Strangles", "tags": ["Options", "Strangle", "15x leverage", "Harvest"],
         "stats": {"subscribers": 424, "aum": "257933.91"}, "creator_details": {"name": "TEST Trader"}},
        {"id": 2, "name": "TEST QH Directional", "tags": ["Futures", "Directional", "1x Leverage"],
         "stats": {"subscribers": 5, "aum": "100"}, "creator_details": {"name": "TEST Trader"}},
    ]
    trades = {"1": [STRANGLE, {**STRANGLE, "trade_id": 64, "roi": "-6.49"}], "2": [OPEN_FUTURE]}

    def handler(request):
        if request.url.path == "/v2/strategies":
            return httpx.Response(200, json={"success": True, "result": strategies})
        if request.url.path == "/v2/strategies/live_analytics":
            assert request.url.params["duration"] == "7d"
            return httpx.Response(200, json={"success": True, "result": [
                {"strategy_id": 1, "roi": "-4.77", "max_drawdown": "6.38", "no_of_trades": 2},
                {"strategy_id": 2, "roi": "0.00", "max_drawdown": "0.00", "no_of_trades": 0}]})
        if request.url.path == "/v2/strategies/trades":
            return httpx.Response(200, json={"success": True,
                                             "result": trades[request.url.params["strategy_id"]]})
        return httpx.Response(404)

    return httpx.Client(base_url="https://fake.delta", transport=httpx.MockTransport(handler))


def test_fetch_and_build_rows(tmp_path):
    rows = build_rows(fetch_all(client=fake_delta()))
    (strangles, legs), (directional, _) = rows
    assert strangles["provider"] == "TEST Trader" and strangles["underlying"] == "BTC"
    assert strangles["instrument_type"] == "options" and strangles["style"] == "strangle"
    assert strangles["leverage"] == 15 and strangles["subscribers"] == 424
    assert strangles["returns_7d_pct"] == Decimal("-4.77") and strangles["drawdown_pct"] == Decimal("6.38")
    assert strangles["worst_trade_pct"] == Decimal("-6.49")
    assert len(legs) == 4
    assert directional["underlying"] == "XRP" and directional["instrument_type"] == "futures"
    assert directional["returns_7d_pct"] is None
    assert directional["drawdown_pct"] is None

    strategies_csv, positions_csv = write_csvs(rows, tmp_path)
    assert "TEST QH Strangles" in strategies_csv.read_text(encoding="utf-8")
    assert len(positions_csv.read_text(encoding="utf-8").splitlines()) == 1 + 5


def test_save_inserts_then_updates_without_duplicates():
    connection = engine.connect()
    transaction = connection.begin()
    db = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        rows = build_rows(fetch_all(client=fake_delta()))
        save(db, rows)
        save(db, rows)
        strategy = db.scalars(select(Strategy).where(Strategy.name == "TEST QH Strangles")).one()
        positions = db.scalars(select(Position).where(Position.strategy_id == strategy.id)).all()
        assert len(positions) == 4
        assert {p.side for p in positions} == {"short"}
    finally:
        db.close()
        transaction.rollback()
        connection.close()
=======
from datetime import datetime, timezone
from decimal import Decimal

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.data_sources.delta_strategies import (
    build_rows, fetch_all, save, symbol_info, trade_to_positions, write_csvs,
)
from app.database.connection import engine
from app.database.models import Position, Strategy


def fill(symbol, side, size, price, at):
    return {"product_symbol": symbol, "side": side, "size": str(size), "price": str(price),
            "created_at": at, "contract_value": "0.001"}


STRANGLE = {"trade_id": 63, "roi": "3.15", "fills": [
    fill("P-BTC-58600-281126", "buy", 125, 0, "2026-11-28T12:00:00Z"),
    fill("C-BTC-60400-281126", "buy", 125, 0, "2026-11-28T12:00:00Z"),
    fill("P-BTC-58600-281126", "sell", 125, 142, "2026-11-27T18:00:00Z"),
    fill("C-BTC-60400-281126", "sell", 125, 120.5, "2026-11-27T18:00:00Z"),
]}
OPEN_FUTURE = {"trade_id": 7, "roi": None, "fills": [
    fill("XRPUSD", "buy", 100, 0.80, "2026-12-08T10:00:00Z"),
    fill("XRPUSD", "buy", 300, 0.84, "2026-12-08T11:00:00Z"),
]}


def test_symbol_info():
    call = symbol_info("C-BTC-60400-281126")
    assert call == {"contract_type": "call", "underlying": "BTC", "strike": Decimal("60400"),
                    "expiry": datetime(2026, 11, 28, 12, tzinfo=timezone.utc)}
    assert symbol_info("P-ETH-1530-051226")["contract_type"] == "put"
    assert symbol_info("XAUTUSD") == {"contract_type": "future", "underlying": "XAUT",
                                      "strike": None, "expiry": None}


def test_strangle_becomes_two_short_legs():
    legs = {p["symbol"]: p for p in trade_to_positions(STRANGLE)}
    put = legs["P-BTC-58600-281126"]
    assert put["side"] == "short" and put["quantity_lots"] == 125
    assert put["entry_price"] == 142 and put["strike"] == 58600
    assert put["opened_at"] == datetime(2026, 11, 27, 18, tzinfo=timezone.utc)
    assert put["closed_at"] == datetime(2026, 11, 28, 12, tzinfo=timezone.utc)
    assert put["pnl_pct"] == Decimal("3.15")
    assert legs["C-BTC-60400-281126"]["entry_price"] == Decimal("120.5")


def test_open_future_averages_entry_and_stays_open():
    (leg,) = trade_to_positions(OPEN_FUTURE)
    assert leg["side"] == "long" and leg["contract_type"] == "future"
    assert leg["quantity_lots"] == 400
    assert leg["entry_price"] == Decimal("0.83")
    assert leg["closed_at"] is None and leg["pnl_pct"] is None


def fake_delta():
    strategies = [
        {"id": 1, "name": "TEST QH Strangles", "tags": ["Options", "Strangle", "15x leverage", "Harvest"],
         "stats": {"subscribers": 424, "aum": "257933.91"}, "creator_details": {"name": "TEST Trader"}},
        {"id": 2, "name": "TEST QH Directional", "tags": ["Futures", "Directional", "1x Leverage"],
         "stats": {"subscribers": 5, "aum": "100"}, "creator_details": {"name": "TEST Trader"}},
    ]
    trades = {"1": [STRANGLE, {**STRANGLE, "trade_id": 64, "roi": "-6.49"}], "2": [OPEN_FUTURE]}

    def handler(request):
        if request.url.path == "/v2/strategies":
            return httpx.Response(200, json={"success": True, "result": strategies})
        if request.url.path == "/v2/strategies/live_analytics":
            assert request.url.params["duration"] == "7d"
            return httpx.Response(200, json={"success": True, "result": [
                {"strategy_id": 1, "roi": "-4.77", "max_drawdown": "6.38", "no_of_trades": 2},
                {"strategy_id": 2, "roi": "0.00", "max_drawdown": "0.00", "no_of_trades": 0}]})
        if request.url.path == "/v2/strategies/trades":
            return httpx.Response(200, json={"success": True,
                                             "result": trades[request.url.params["strategy_id"]]})
        return httpx.Response(404)

    return httpx.Client(base_url="https://fake.delta", transport=httpx.MockTransport(handler))


def test_fetch_and_build_rows(tmp_path):
    rows = build_rows(fetch_all(client=fake_delta()))
    (strangles, legs), (directional, _) = rows
    assert strangles["provider"] == "TEST Trader" and strangles["underlying"] == "BTC"
    assert strangles["instrument_type"] == "options" and strangles["style"] == "strangle"
    assert strangles["leverage"] == 15 and strangles["subscribers"] == 424
    assert strangles["returns_7d_pct"] == Decimal("-4.77") and strangles["drawdown_pct"] == Decimal("6.38")
    assert strangles["worst_trade_pct"] == Decimal("-6.49")
    assert len(legs) == 4
    assert directional["underlying"] == "XRP" and directional["instrument_type"] == "futures"
    assert directional["returns_7d_pct"] is None
    assert directional["drawdown_pct"] is None

    strategies_csv, positions_csv = write_csvs(rows, tmp_path)
    assert "TEST QH Strangles" in strategies_csv.read_text(encoding="utf-8")
    assert len(positions_csv.read_text(encoding="utf-8").splitlines()) == 1 + 5


def test_save_inserts_then_updates_without_duplicates():
    connection = engine.connect()
    transaction = connection.begin()
    db = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        rows = build_rows(fetch_all(client=fake_delta()))
        save(db, rows)
        save(db, rows)
        strategy = db.scalars(select(Strategy).where(Strategy.name == "TEST QH Strangles")).one()
        positions = db.scalars(select(Position).where(Position.strategy_id == strategy.id)).all()
        assert len(positions) == 4
        assert {p.side for p in positions} == {"short"}
    finally:
        db.close()
        transaction.rollback()
        connection.close()
>>>>>>> 6488a95ea83919792cde70b174690809fc3504c8
