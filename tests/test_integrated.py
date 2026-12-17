from datetime import timedelta

import pytest

from app.engines import crash_test as ct
from tests.test_crash_test_api import (
    ASSET, START, add_long_future, add_strangle, iso, market, scenarios,
)


@pytest.fixture(autouse=True)
def lot_size_for_test_asset(monkeypatch):
    monkeypatch.setitem(ct.CONTRACT_SIZES, ASSET, 0.001)


def db_session():
    from app.database.connection import get_db
    from app.main import app
    return next(app.dependency_overrides[get_db]())


def add_short_future(client, name="TEST QH Short"):
    sid = client.post("/strategies", json={"name": name, "provider": "Test", "underlying": ASSET,
                                           "instrument_type": "futures", "subscribers": 10,
                                           "total_subscribed_usd": 50000}).json()["id"]
    client.post(f"/strategies/{sid}/positions", json={
        "symbol": f"{ASSET}USD", "underlying": ASSET, "contract_type": "future", "side": "short",
        "quantity_lots": 100, "entry_price": 59500, "opened_at": iso(START + timedelta(days=29))})
    return sid


def score(ids):
    from app.jobs.score_all import run
    cards, _, _ = run(db_session(), ids)
    return cards



def test_risk_card_puts_every_engine_together(client, market, scenarios):
    sid = add_short_future(client)
    score([sid])
    card = client.get(f"/strategies/{sid}/risk-card").json()
    assert card["has_enough_data"] and card["days_used"] == 696
    up = next(line for line in card["crash"] if line["scenario_id"] == scenarios[0])
    assert up["loss_pct"] == pytest.approx(-59.5, abs=0.1)
    assert card["worst_scenario_loss_pct"] == pytest.approx(-59.5, abs=0.1)
    assert card["es_99_pct"] == pytest.approx(-65.45, abs=0.05)
    assert card["greeks"][0]["delta_usd_per_1pct"] == pytest.approx(-59.5)
    assert card["money_at_risk_99_usd"] == pytest.approx(50000 * card["var_99_pct"] / 100, abs=1)
    assert "1 day in 100" in card["summary"]

    score([sid])
    assert [c["strategy_id"] for c in client.get("/risk-cards").json()].count(sid) == 1
    assert client.get("/strategies/999999999/risk-card").status_code == 404


def test_marketplace_counts_subscriber_money(client, market, scenarios):
    sid = add_short_future(client)
    score([sid])
    body = client.get("/marketplace/risk").json()
    mine = next(s for s in body["by_strategy"] if s["strategy_id"] == sid)
    assert mine["total_subscribed_usd"] == 50000 and mine["money_at_risk_99_usd"] < 0
    assert "rough sizes" in body["caveat"]



def test_what_if_finds_the_hedge(client, market):
    long_id, short_id = add_long_future(client), add_short_future(client)
    body = client.post("/portfolio/what-if", json={
        "days": 60, "include_other_strategies": False, "max_share_pct": 100,
        "holdings": [{"strategy_id": long_id, "amount_usd": 900}, {"strategy_id": short_id, "amount_usd": 100}],
    }).json()
    current = body["plans"][0]
    assert current["kind"] == "current" and current["es_99_usd"] < -400
    mix = next(p for p in body["plans"] if p["kind"] == "safer_mix")
    assert mix["es_99_usd"] == pytest.approx(0, abs=1)
    assert {h["amount_usd"] for h in mix["holdings"]} == {500.0}
    assert "not advice" in body["explanation"]
    stop = next(p for p in body["plans"] if p["title"].startswith("A 10%"))
    assert stop["es_99_usd"] >= -100 - 1e-6



def test_subscriber_crud(client, market):
    sid = add_long_future(client)
    sub = client.post("/subscribers", json={"name": "TEST Asha"}).json()
    assert client.post("/subscribers", json={"name": "TEST Asha"}).status_code == 409
    s1 = client.post(f"/subscribers/{sub['id']}/subscriptions",
                     json={"strategy_id": sid, "amount_usd": 300, "stop_loss_pct": 25}).json()
    assert s1["strategy_name"] == "TEST QH Long" and s1["stop_loss_pct"] == 25
    assert client.post(f"/subscribers/{sub['id']}/subscriptions",
                       json={"strategy_id": sid, "amount_usd": 1}).status_code == 409
    assert client.post(f"/subscribers/{sub['id']}/subscriptions",
                       json={"strategy_id": 999999999, "amount_usd": 1}).status_code == 404
    assert client.post(f"/subscribers/{sub['id']}/subscriptions",
                       json={"strategy_id": sid, "amount_usd": 1, "stop_loss_pct": 2}).status_code == 422
    changed = client.patch(f"/subscriptions/{s1['id']}", json={"amount_usd": 450, "stop_loss_pct": None}).json()
    assert changed["amount_usd"] == 450 and changed["stop_loss_pct"] is None
    assert client.get(f"/subscribers/{sub['id']}").json()["total_usd"] == 450
    assert client.delete(f"/subscriptions/{s1['id']}").status_code == 204
    assert client.delete(f"/subscribers/{sub['id']}").status_code == 204
    assert client.get(f"/subscribers/{sub['id']}").status_code == 404


def test_subscriber_report(client, market, scenarios):
    strangle, long_id = add_strangle(client), add_long_future(client)
    asha = client.post("/subscribers", json={"name": "TEST Asha"}).json()["id"]
    ravi = client.post("/subscribers", json={"name": "TEST Ravi"}).json()["id"]
    for sid, amount in ((strangle, 300), (long_id, 300)):
        client.post(f"/subscribers/{asha}/subscriptions", json={"strategy_id": sid, "amount_usd": amount})
    rule = {"strategy_id": strangle, "scenario_id": scenarios[1], "metric": "loss_pct", "threshold": 40}
    client.post("/rules", json={**rule, "name": "TEST Asha's rule", "subscriber_id": asha})
    client.post("/rules", json={**rule, "name": "TEST Ravi's rule", "subscriber_id": ravi})
    client.post(f"/strategies/{strangle}/crash-test", json={"scenario_ids": scenarios, "trades_to_test": 1})

    report = client.get(f"/subscribers/{asha}/report", params={"include_other_strategies": False}).json()
    assert report["subscriber"]["total_usd"] == 600
    assert report["fall_together_total"] >= 1
    names = {r["rule_name"] for r in report["rules"]["results"]}
    assert "TEST Asha's rule" in names and "TEST Ravi's rule" not in names
    assert report["what_if"]["has_enough_data"] and report["what_if"]["plans"][0]["kind"] == "current"

    empty = client.post("/subscribers", json={"name": "TEST Empty"}).json()["id"]
    assert client.get(f"/subscribers/{empty}/report").status_code == 422
    assert client.post("/rules", json={**rule, "name": "TEST bad", "subscriber_id": 999999999}).status_code == 404
