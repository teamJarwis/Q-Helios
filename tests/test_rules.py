import pytest

from app.engines import crash_test
from app.engines.rules import check
from tests.test_crash_test_api import ASSET, add_strangle, market, scenarios


@pytest.fixture(autouse=True)
def lot_size_for_test_asset(monkeypatch):
    monkeypatch.setitem(crash_test.CONTRACT_SIZES, ASSET, 0.001)


def base(**changes):
    values = dict(rule_name="R", metric="loss_pct", threshold=40, action="alert", stop_loss_pct=None,
                  strategy_name="S", scenario_name="BTC −10%", has_enough_data=True,
                  loss_pct=-60.0, near_miss_count=0)
    return {**values, **changes}



def test_loss_rule_fires_only_past_the_limit():
    assert check(**base()).status == "triggered"
    assert check(**base(loss_pct=-30.0)).status == "ok"
    assert check(**base(loss_pct=-40.0)).status == "triggered"
    assert check(**base(loss_pct=12.0)).status == "ok"


def test_stop_loss_rule_shows_the_loss_with_the_stop():
    result = check(**base(action="stop_loss", stop_loss_pct=20))
    assert result.loss_with_stop_pct == -20
    assert "20% stop-loss" in result.message and "slider" in result.message
    assert "doesn't change it for you" in result.message
    assert result.slider_pct == 20


def test_alerts_and_quiet_rules_give_no_slider_value():
    assert check(**base()).slider_pct is None
    assert check(**base(action="stop_loss", stop_loss_pct=20, loss_pct=-5.0)).slider_pct is None


def test_no_number_is_never_checked():
    result = check(**base(has_enough_data=False, loss_pct=None))
    assert result.status == "no_number" and result.value is None


def test_near_miss_rule():
    assert check(**base(metric="near_miss_count", threshold=2, near_miss_count=3)).status == "triggered"
    assert check(**base(metric="near_miss_count", threshold=2, near_miss_count=1)).status == "ok"



def test_rule_crud_and_validation(client, scenarios):
    sid = add_strangle(client)
    rule = {"name": "TEST rule", "strategy_id": sid, "scenario_id": scenarios[1],
            "metric": "loss_pct", "threshold": 40, "action": "stop_loss", "stop_loss_pct": 20}
    created = client.post("/rules", json=rule)
    assert created.status_code == 201
    rid = created.json()["id"]
    assert client.get(f"/rules/{rid}").json()["stop_loss_pct"] == 20
    assert client.post("/rules", json=rule).status_code == 409

    for bad in ({"scenario_id": None},
                {"stop_loss_pct": None},
                {"action": "alert"},
                {"stop_loss_pct": 2},
                {"threshold": 150},
                {"metric": "guess"}):
        assert client.post("/rules", json={**rule, "name": "TEST bad", **bad}).status_code == 422
    assert client.post("/rules", json={**rule, "name": "TEST bad", "strategy_id": 999999999}).status_code == 404

    changed = client.patch(f"/rules/{rid}", json={"action": "alert"}).json()
    assert changed["action"] == "alert" and changed["stop_loss_pct"] is None
    assert client.patch(f"/rules/{rid}", json={"scenario_id": None}).status_code == 422
    assert client.patch(f"/rules/{rid}", json={"name": None}).status_code == 422

    assert client.delete(f"/rules/{rid}").status_code == 204
    assert client.get(f"/rules/{rid}").status_code == 404


def test_check_uses_the_newest_crash_test(client, market, scenarios):
    sid = add_strangle(client)
    client.post("/rules", json={"name": "TEST strangle stop", "strategy_id": sid, "scenario_id": scenarios[1],
                                "metric": "loss_pct", "threshold": 40, "action": "stop_loss", "stop_loss_pct": 20})
    client.post("/rules", json={"name": "TEST near misses", "strategy_id": sid,
                                "metric": "near_miss_count", "threshold": 1})
    off = client.post("/rules", json={"name": "TEST off", "strategy_id": sid, "scenario_id": scenarios[1],
                                      "metric": "loss_pct", "threshold": 1, "enabled": False}).json()["id"]

    before = client.post("/rules/check", json={}).json()
    assert any("TEST strangle stop" in why for why in before["not_tested"])

    client.post(f"/strategies/{sid}/crash-test", json={"scenario_ids": scenarios, "trades_to_test": 1})
    body = client.post("/rules/check", json={}).json()
    mine = [r for r in body["results"] if r["strategy_id"] == sid]
    assert all(r["rule_id"] != off for r in mine)

    stop = next(r for r in mine if r["rule_name"] == "TEST strangle stop")
    assert stop["status"] == "triggered"
    assert stop["value"] == pytest.approx(-60.12, abs=0.05)
    assert stop["loss_with_stop_pct"] == -20

    near = {r["scenario_id"]: r["status"] for r in mine if r["rule_name"] == "TEST near misses"}
    assert near == {scenarios[0]: "triggered", scenarios[1]: "ok"}
    assert mine[0]["status"] == "triggered"

    only_off = client.post("/rules/check", json={"rule_ids": [off]}).json()
    assert only_off["checked"] == 1 and only_off["triggered"] == 1
