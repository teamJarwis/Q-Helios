<<<<<<< HEAD
from datetime import datetime, timedelta, timezone

import pytest

from app.engines import crash_test

ASSET = "QHTEST"
START = datetime(2026, 11, 1, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def lot_size_for_test_asset(monkeypatch):
    monkeypatch.setitem(crash_test.CONTRACT_SIZES, ASSET, 0.001)


def iso(moment: datetime) -> str:
    return moment.isoformat().replace("+00:00", "Z")


@pytest.fixture
def market(client):
    candles = []
    for h in range(30 * 24):
        price = 66045.0 if 240 <= h < 300 else 59500.0
        candles.append({"symbol": f"{ASSET}USD", "observed_at": iso(START + timedelta(hours=h)),
                        "close": price, "high": price, "low": price})
    assert client.post("/market-data/bulk", json={"candles": candles}).status_code == 200


@pytest.fixture
def scenarios(client):
    ids = []
    for move in (10, -10):
        r = client.post("/scenarios", json={"name": f"TEST {ASSET} {move:+}%", "kind": "fixed",
                                            "shocks": {ASSET: move}})
        ids.append(r.json()["id"])
    return ids


def add_strangle(client, name="TEST QH Strangles"):
    sid = client.post("/strategies", json={"name": name, "provider": "Test",
                                           "underlying": ASSET, "instrument_type": "options"}).json()["id"]
    opened, closed = START + timedelta(days=26, hours=12), START + timedelta(days=27, hours=12)
    for kind, strike in (("call", 60400), ("put", 58600)):
        r = client.post(f"/strategies/{sid}/positions", json={
            "symbol": f"{kind}-{strike}", "underlying": ASSET, "contract_type": kind,
            "side": "short", "strike": strike, "expiry": iso(closed), "quantity_lots": 125,
            "entry_price": 120, "opened_at": iso(opened), "closed_at": iso(closed)})
        assert r.status_code == 201
    client.post(f"/strategies/{sid}/positions", json={
        "symbol": "old", "underlying": ASSET, "contract_type": "call", "side": "short",
        "strike": 61000, "quantity_lots": 1, "opened_at": iso(START + timedelta(days=4)),
        "closed_at": iso(START + timedelta(days=5))})
    return sid


def add_long_future(client):
    sid = client.post("/strategies", json={"name": "TEST QH Long", "provider": "Test",
                                           "underlying": ASSET, "instrument_type": "futures"}).json()["id"]
    client.post(f"/strategies/{sid}/positions", json={
        "symbol": f"{ASSET}USD", "underlying": ASSET, "contract_type": "future", "side": "long",
        "quantity_lots": 100, "entry_price": 59500, "opened_at": iso(START + timedelta(days=29))})
    return sid


def test_crash_test_runs_saves_and_explains(client, market, scenarios):
    sid = add_strangle(client)
    response = client.post(f"/strategies/{sid}/crash-test",
                           json={"scenario_ids": scenarios, "trades_to_test": 1})
    assert response.status_code == 200
    body = response.json()
    up, down = body["results"]

    assert up["loss_pct"] == pytest.approx(-60.12, abs=0.05)
    assert down["loss_pct"] == pytest.approx(-60.12, abs=0.05)
    assert up["loss_low_pct"] < up["loss_pct"] < up["loss_high_pct"]

    assert up["near_miss_count"] == 1
    assert up["near_misses"][0]["move_pct"] == pytest.approx(11.0)
    assert down["near_miss_count"] == 0

    assert "lose about 60%" in up["explanation"]
    assert "1 time while the strategy was out" in up["explanation"]
    assert "latest trade (27 Nov 2026)" in up["based_on"]
    assert body["engine_ms"] < 50

    stored = client.get("/crash-test-results", params={"strategy_id": sid}).json()
    assert {r["id"] for r in stored} == {up["result_id"], down["result_id"]}
    assert client.get(f"/crash-test-results/{up['result_id']}").json()["near_miss_count"] == 1


def test_usual_position_is_the_median_of_recent_trades(client, market, scenarios):
    sid = add_strangle(client)
    up = client.post(f"/strategies/{sid}/crash-test",
                     json={"scenario_ids": scenarios, "save": False}).json()["results"][0]
    slide_trade = client.post(f"/strategies/{sid}/crash-test",
                              json={"scenario_ids": scenarios, "save": False, "trades_to_test": 1}
                              ).json()["results"][0]
    assert "a typical one of its last 2 trades (05 Nov – 27 Nov 2026)" in up["explanation"]
    assert up["loss_low_pct"] <= slide_trade["loss_low_pct"]
    assert slide_trade["loss_pct"] < up["loss_pct"] < 0


def test_losses_stop_at_the_stake_or_the_stop_loss(client, market):
    jump = client.post("/scenarios", json={"name": f"TEST {ASSET} +40%", "kind": "fixed",
                                           "shocks": {ASSET: 40}}).json()["id"]
    sid = add_strangle(client)
    base = {"scenario_ids": [jump], "save": False, "trades_to_test": 1}
    plain = client.post(f"/strategies/{sid}/crash-test", json=base).json()["results"][0]
    assert plain["loss_pct"] == -100 and plain["loss_low_pct"] == -100
    assert plain["pnl_usd"] == -1000
    assert "liquidated first" in plain["explanation"]

    stopped = client.post(f"/strategies/{sid}/crash-test",
                          json={**base, "stop_loss_pct": 30}).json()["results"][0]
    assert stopped["loss_pct"] == -30
    assert "with your 30% stop-loss" in stopped["explanation"]
    assert "jump past a stop" in stopped["explanation"]

    assert client.post(f"/strategies/{sid}/crash-test",
                       json={**base, "stop_loss_pct": 2}).status_code == 422


def test_latest_only_keeps_newest_result(client, market, scenarios):
    sid = add_strangle(client)
    client.post(f"/strategies/{sid}/crash-test", json={"scenario_ids": scenarios})
    second = client.post(f"/strategies/{sid}/crash-test", json={"scenario_ids": scenarios}).json()

    latest = client.get("/crash-test-results", params={"strategy_id": sid}).json()
    assert sorted(r["id"] for r in latest) == sorted(r["result_id"] for r in second["results"])
    everything = client.get("/crash-test-results",
                            params={"strategy_id": sid, "latest_only": False}).json()
    assert len(everything) == 4


def test_no_positions_means_no_number(client, scenarios):
    sid = client.post("/strategies", json={"name": "TEST empty", "provider": "Test",
                                           "underlying": ASSET, "instrument_type": "options"}).json()["id"]
    result = client.post(f"/strategies/{sid}/crash-test",
                         json={"scenario_ids": scenarios, "save": False}).json()["results"][0]
    assert result["has_enough_data"] is False
    assert result["loss_pct"] is None
    assert result["explanation"].startswith("No number")
    assert result["result_id"] is None


def test_crash_test_errors(client, scenarios):
    assert client.post("/strategies/999999999/crash-test",
                       json={"scenario_ids": scenarios}).status_code == 404
    sid = add_strangle(client)
    assert client.post(f"/strategies/{sid}/crash-test",
                       json={"scenario_ids": [999999999]}).status_code == 404
    assert client.post(f"/strategies/{sid}/crash-test",
                       json={"scenario_ids": scenarios, "method": "guess"}).status_code == 422


def test_portfolio_fall_together_warning(client, market, scenarios):
    strangle = add_strangle(client)
    long_future = add_long_future(client)
    response = client.post("/portfolio/crash-test", json={
        "holdings": [{"strategy_id": strangle, "amount_usd": 300}],
        "candidate": {"strategy_id": long_future, "amount_usd": 300},
        "scenario_ids": scenarios,
        "trades_to_test": 1,
    })
    assert response.status_code == 200
    body = response.json()
    up, down = body["scenarios"]

    assert up["pnl_usd"] == pytest.approx((-60.125 + 59.5) * 3, abs=0.5)
    assert body["worst_scenario_id"] == scenarios[1]
    assert down["pnl_usd"] == pytest.approx(-(60.125 + 59.5) * 3, abs=0.5)

    assert len(body["fall_together"]) == 1
    assert body["fall_together"][0]["scenario_ids"] == [scenarios[1]]
    assert "would both lose" in body["candidate_warning"]
    assert body["worst_without_candidate_usd"] == pytest.approx(-180.38, abs=0.1)
    assert body["engine_ms"] < 50


def test_portfolio_errors(client, scenarios):
    strangle = add_strangle(client)
    same = {"strategy_id": strangle, "amount_usd": 100}
    assert client.post("/portfolio/crash-test", json={
        "holdings": [same], "candidate": same, "scenario_ids": scenarios}).status_code == 422
    assert client.post("/portfolio/crash-test", json={
        "holdings": [same, same], "scenario_ids": scenarios}).status_code == 422
    assert client.post("/portfolio/crash-test", json={
        "holdings": [{"strategy_id": 999999999, "amount_usd": 1}],
        "scenario_ids": scenarios}).status_code == 404


def add_two_sided_future(client):
    sid = client.post("/strategies", json={"name": "TEST QH Two-sided", "provider": "Test",
                                           "underlying": ASSET, "instrument_type": "futures"}).json()["id"]
    for day, side in ((20, "long"), (22, "long"), (24, "short"), (26, "short")):
        opened = START + timedelta(days=day)
        client.post(f"/strategies/{sid}/positions", json={
            "symbol": f"{ASSET}USD", "underlying": ASSET, "contract_type": "future", "side": side,
            "quantity_lots": 100, "entry_price": 59500, "opened_at": iso(opened),
            "closed_at": iso(opened + timedelta(hours=6))})
    return sid


def set_model_guess(sid, side, accuracy):
    from app.database.connection import get_db
    from app.database.models import Strategy
    from app.main import app

    db = next(app.dependency_overrides[get_db]())
    strategy = db.get(Strategy, sid)
    strategy.model_side, strategy.model_side_accuracy_pct = side, accuracy
    db.commit()


def test_position_model_picks_the_side_to_test(client, market, scenarios):
    sid = add_two_sided_future(client)
    up = {"scenario_ids": [scenarios[0]], "save": False}
    both = client.post(f"/strategies/{sid}/crash-test", json=up).json()["results"][0]
    assert both["loss_low_pct"] < 0 < both["loss_high_pct"]

    client.patch(f"/strategies/{sid}", json={"model_side": "short"})
    assert client.get(f"/strategies/{sid}").json()["model_side"] is None

    set_model_guess(sid, "short", 88)
    short = client.post(f"/strategies/{sid}/crash-test", json=up).json()["results"][0]
    assert short["loss_pct"] == pytest.approx(-59.5, abs=0.1)
    assert short["loss_high_pct"] < 0
    assert "last 2 short trades" in short["explanation"]
    assert "expects its next trade to be short (it guessed right 88%" in short["explanation"]
    assert client.get(f"/strategies/{sid}").json()["model_side"] == "short"

    off = client.post(f"/strategies/{sid}/crash-test", json={**up, "use_position_model": False}).json()["results"][0]
    assert off["loss_low_pct"] == both["loss_low_pct"] and "position model" not in off["explanation"]
=======
from datetime import datetime, timedelta, timezone

import pytest

from app.engines import crash_test

ASSET = "QHTEST"
START = datetime(2026, 11, 1, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def lot_size_for_test_asset(monkeypatch):
    monkeypatch.setitem(crash_test.CONTRACT_SIZES, ASSET, 0.001)


def iso(moment: datetime) -> str:
    return moment.isoformat().replace("+00:00", "Z")


@pytest.fixture
def market(client):
    candles = []
    for h in range(30 * 24):
        price = 66045.0 if 240 <= h < 300 else 59500.0
        candles.append({"symbol": f"{ASSET}USD", "observed_at": iso(START + timedelta(hours=h)),
                        "close": price, "high": price, "low": price})
    assert client.post("/market-data/bulk", json={"candles": candles}).status_code == 200


@pytest.fixture
def scenarios(client):
    ids = []
    for move in (10, -10):
        r = client.post("/scenarios", json={"name": f"TEST {ASSET} {move:+}%", "kind": "fixed",
                                            "shocks": {ASSET: move}})
        ids.append(r.json()["id"])
    return ids


def add_strangle(client, name="TEST QH Strangles"):
    sid = client.post("/strategies", json={"name": name, "provider": "Test",
                                           "underlying": ASSET, "instrument_type": "options"}).json()["id"]
    opened, closed = START + timedelta(days=26, hours=12), START + timedelta(days=27, hours=12)
    for kind, strike in (("call", 60400), ("put", 58600)):
        r = client.post(f"/strategies/{sid}/positions", json={
            "symbol": f"{kind}-{strike}", "underlying": ASSET, "contract_type": kind,
            "side": "short", "strike": strike, "expiry": iso(closed), "quantity_lots": 125,
            "entry_price": 120, "opened_at": iso(opened), "closed_at": iso(closed)})
        assert r.status_code == 201
    client.post(f"/strategies/{sid}/positions", json={
        "symbol": "old", "underlying": ASSET, "contract_type": "call", "side": "short",
        "strike": 61000, "quantity_lots": 1, "opened_at": iso(START + timedelta(days=4)),
        "closed_at": iso(START + timedelta(days=5))})
    return sid


def add_long_future(client):
    sid = client.post("/strategies", json={"name": "TEST QH Long", "provider": "Test",
                                           "underlying": ASSET, "instrument_type": "futures"}).json()["id"]
    client.post(f"/strategies/{sid}/positions", json={
        "symbol": f"{ASSET}USD", "underlying": ASSET, "contract_type": "future", "side": "long",
        "quantity_lots": 100, "entry_price": 59500, "opened_at": iso(START + timedelta(days=29))})
    return sid


def test_crash_test_runs_saves_and_explains(client, market, scenarios):
    sid = add_strangle(client)
    response = client.post(f"/strategies/{sid}/crash-test",
                           json={"scenario_ids": scenarios, "trades_to_test": 1})
    assert response.status_code == 200
    body = response.json()
    up, down = body["results"]

    assert up["loss_pct"] == pytest.approx(-60.12, abs=0.05)
    assert down["loss_pct"] == pytest.approx(-60.12, abs=0.05)
    assert up["loss_low_pct"] < up["loss_pct"] < up["loss_high_pct"]

    assert up["near_miss_count"] == 1
    assert up["near_misses"][0]["move_pct"] == pytest.approx(11.0)
    assert down["near_miss_count"] == 0

    assert "lose about 60%" in up["explanation"]
    assert "1 time while the strategy was out" in up["explanation"]
    assert "latest trade (27 Nov 2026)" in up["based_on"]
    assert body["engine_ms"] < 50

    stored = client.get("/crash-test-results", params={"strategy_id": sid}).json()
    assert {r["id"] for r in stored} == {up["result_id"], down["result_id"]}
    assert client.get(f"/crash-test-results/{up['result_id']}").json()["near_miss_count"] == 1


def test_usual_position_is_the_median_of_recent_trades(client, market, scenarios):
    sid = add_strangle(client)
    up = client.post(f"/strategies/{sid}/crash-test",
                     json={"scenario_ids": scenarios, "save": False}).json()["results"][0]
    slide_trade = client.post(f"/strategies/{sid}/crash-test",
                              json={"scenario_ids": scenarios, "save": False, "trades_to_test": 1}
                              ).json()["results"][0]
    assert "a typical one of its last 2 trades (05 Nov – 27 Nov 2026)" in up["explanation"]
    assert up["loss_low_pct"] <= slide_trade["loss_low_pct"]
    assert slide_trade["loss_pct"] < up["loss_pct"] < 0


def test_losses_stop_at_the_stake_or_the_stop_loss(client, market):
    jump = client.post("/scenarios", json={"name": f"TEST {ASSET} +40%", "kind": "fixed",
                                           "shocks": {ASSET: 40}}).json()["id"]
    sid = add_strangle(client)
    base = {"scenario_ids": [jump], "save": False, "trades_to_test": 1}
    plain = client.post(f"/strategies/{sid}/crash-test", json=base).json()["results"][0]
    assert plain["loss_pct"] == -100 and plain["loss_low_pct"] == -100
    assert plain["pnl_usd"] == -1000
    assert "liquidated first" in plain["explanation"]

    stopped = client.post(f"/strategies/{sid}/crash-test",
                          json={**base, "stop_loss_pct": 30}).json()["results"][0]
    assert stopped["loss_pct"] == -30
    assert "with your 30% stop-loss" in stopped["explanation"]
    assert "jump past a stop" in stopped["explanation"]

    assert client.post(f"/strategies/{sid}/crash-test",
                       json={**base, "stop_loss_pct": 2}).status_code == 422


def test_latest_only_keeps_newest_result(client, market, scenarios):
    sid = add_strangle(client)
    client.post(f"/strategies/{sid}/crash-test", json={"scenario_ids": scenarios})
    second = client.post(f"/strategies/{sid}/crash-test", json={"scenario_ids": scenarios}).json()

    latest = client.get("/crash-test-results", params={"strategy_id": sid}).json()
    assert sorted(r["id"] for r in latest) == sorted(r["result_id"] for r in second["results"])
    everything = client.get("/crash-test-results",
                            params={"strategy_id": sid, "latest_only": False}).json()
    assert len(everything) == 4


def test_no_positions_means_no_number(client, scenarios):
    sid = client.post("/strategies", json={"name": "TEST empty", "provider": "Test",
                                           "underlying": ASSET, "instrument_type": "options"}).json()["id"]
    result = client.post(f"/strategies/{sid}/crash-test",
                         json={"scenario_ids": scenarios, "save": False}).json()["results"][0]
    assert result["has_enough_data"] is False
    assert result["loss_pct"] is None
    assert result["explanation"].startswith("No number")
    assert result["result_id"] is None


def test_crash_test_errors(client, scenarios):
    assert client.post("/strategies/999999999/crash-test",
                       json={"scenario_ids": scenarios}).status_code == 404
    sid = add_strangle(client)
    assert client.post(f"/strategies/{sid}/crash-test",
                       json={"scenario_ids": [999999999]}).status_code == 404
    assert client.post(f"/strategies/{sid}/crash-test",
                       json={"scenario_ids": scenarios, "method": "guess"}).status_code == 422


def test_portfolio_fall_together_warning(client, market, scenarios):
    strangle = add_strangle(client)
    long_future = add_long_future(client)
    response = client.post("/portfolio/crash-test", json={
        "holdings": [{"strategy_id": strangle, "amount_usd": 300}],
        "candidate": {"strategy_id": long_future, "amount_usd": 300},
        "scenario_ids": scenarios,
        "trades_to_test": 1,
    })
    assert response.status_code == 200
    body = response.json()
    up, down = body["scenarios"]

    assert up["pnl_usd"] == pytest.approx((-60.125 + 59.5) * 3, abs=0.5)
    assert body["worst_scenario_id"] == scenarios[1]
    assert down["pnl_usd"] == pytest.approx(-(60.125 + 59.5) * 3, abs=0.5)

    assert len(body["fall_together"]) == 1
    assert body["fall_together"][0]["scenario_ids"] == [scenarios[1]]
    assert "would both lose" in body["candidate_warning"]
    assert body["worst_without_candidate_usd"] == pytest.approx(-180.38, abs=0.1)
    assert body["engine_ms"] < 50


def test_portfolio_errors(client, scenarios):
    strangle = add_strangle(client)
    same = {"strategy_id": strangle, "amount_usd": 100}
    assert client.post("/portfolio/crash-test", json={
        "holdings": [same], "candidate": same, "scenario_ids": scenarios}).status_code == 422
    assert client.post("/portfolio/crash-test", json={
        "holdings": [same, same], "scenario_ids": scenarios}).status_code == 422
    assert client.post("/portfolio/crash-test", json={
        "holdings": [{"strategy_id": 999999999, "amount_usd": 1}],
        "scenario_ids": scenarios}).status_code == 404


def add_two_sided_future(client):
    sid = client.post("/strategies", json={"name": "TEST QH Two-sided", "provider": "Test",
                                           "underlying": ASSET, "instrument_type": "futures"}).json()["id"]
    for day, side in ((20, "long"), (22, "long"), (24, "short"), (26, "short")):
        opened = START + timedelta(days=day)
        client.post(f"/strategies/{sid}/positions", json={
            "symbol": f"{ASSET}USD", "underlying": ASSET, "contract_type": "future", "side": side,
            "quantity_lots": 100, "entry_price": 59500, "opened_at": iso(opened),
            "closed_at": iso(opened + timedelta(hours=6))})
    return sid


def set_model_guess(sid, side, accuracy):
    from app.database.connection import get_db
    from app.database.models import Strategy
    from app.main import app

    db = next(app.dependency_overrides[get_db]())
    strategy = db.get(Strategy, sid)
    strategy.model_side, strategy.model_side_accuracy_pct = side, accuracy
    db.commit()


def test_position_model_picks_the_side_to_test(client, market, scenarios):
    sid = add_two_sided_future(client)
    up = {"scenario_ids": [scenarios[0]], "save": False}
    both = client.post(f"/strategies/{sid}/crash-test", json=up).json()["results"][0]
    assert both["loss_low_pct"] < 0 < both["loss_high_pct"]

    client.patch(f"/strategies/{sid}", json={"model_side": "short"})
    assert client.get(f"/strategies/{sid}").json()["model_side"] is None

    set_model_guess(sid, "short", 88)
    short = client.post(f"/strategies/{sid}/crash-test", json=up).json()["results"][0]
    assert short["loss_pct"] == pytest.approx(-59.5, abs=0.1)
    assert short["loss_high_pct"] < 0
    assert "last 2 short trades" in short["explanation"]
    assert "expects its next trade to be short (it guessed right 88%" in short["explanation"]
    assert client.get(f"/strategies/{sid}").json()["model_side"] == "short"

    off = client.post(f"/strategies/{sid}/crash-test", json={**up, "use_position_model": False}).json()["results"][0]
    assert off["loss_low_pct"] == both["loss_low_pct"] and "position model" not in off["explanation"]
>>>>>>> 6488a95ea83919792cde70b174690809fc3504c8
