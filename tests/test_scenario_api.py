import pytest

BTC_UP_10 = {
    "name": "TEST BTC +10% in a day",
    "kind": "fixed",
    "shocks": {"BTC": 10},
}

NOV_CRASH = {
    "name": "TEST November BTC drop",
    "description": "A real bad day copied from market history",
    "kind": "historical",
    "shocks": {"btc": -11, "eth": -13},
    "historical_date": "2026-11-21",
}


def test_create_and_read(client):
    created = client.post("/scenarios", json=BTC_UP_10)
    assert created.status_code == 201
    body = created.json()
    assert body["shocks"] == {"BTC": 10.0}
    assert body["horizon_hours"] == 24
    assert body["historical_date"] is None

    fetched = client.get(f"/scenarios/{body['id']}")
    assert fetched.status_code == 200
    assert fetched.json() == body


def test_asset_names_are_tidied(client):
    body = client.post("/scenarios", json=NOV_CRASH).json()
    assert body["shocks"] == {"BTC": -11.0, "ETH": -13.0}
    assert body["historical_date"] == "2026-11-21"


def test_list_filters(client):
    client.post("/scenarios", json=BTC_UP_10)
    client.post("/scenarios", json=NOV_CRASH)
    client.post("/scenarios", json={"name": "TEST ETH only", "kind": "sampled",
                                    "shocks": {"ETH": -8}})

    def test_names(params):
        listed = client.get("/scenarios", params=params).json()
        return {s["name"] for s in listed if s["name"].startswith("TEST")}

    assert test_names({"kind": "historical"}) == {"TEST November BTC drop"}
    assert test_names({"asset": "btc"}) == {"TEST BTC +10% in a day", "TEST November BTC drop"}
    assert test_names({"asset": "ETH", "kind": "sampled"}) == {"TEST ETH only"}


def test_standard_scenarios_are_added_once(client):
    first = client.post("/scenarios/standard")
    assert first.status_code == 200
    names = [s["name"] for s in first.json()]
    assert len(names) == 20
    assert "BTC +10% in a day" in names and "ETH −5% in a day" in names
    assert "XAUT −10% in a day" in names

    second = client.post("/scenarios/standard").json()
    assert [s["id"] for s in second] == [s["id"] for s in first.json()]


def test_update(client):
    scenario_id = client.post("/scenarios", json=BTC_UP_10).json()["id"]
    updated = client.patch(f"/scenarios/{scenario_id}",
                           json={"shocks": {"BTC": 10, "ETH": 12}, "horizon_hours": 48})
    assert updated.status_code == 200
    assert updated.json()["shocks"] == {"BTC": 10.0, "ETH": 12.0}
    assert updated.json()["horizon_hours"] == 48
    assert updated.json()["kind"] == "fixed"


def test_delete(client):
    scenario_id = client.post("/scenarios", json=BTC_UP_10).json()["id"]
    assert client.delete(f"/scenarios/{scenario_id}").status_code == 204
    assert client.get(f"/scenarios/{scenario_id}").status_code == 404


def test_missing_scenario_is_404(client):
    assert client.get("/scenarios/999999999").status_code == 404
    assert client.patch("/scenarios/999999999", json={"horizon_hours": 1}).status_code == 404
    assert client.delete("/scenarios/999999999").status_code == 404


def test_duplicate_name_is_409(client):
    assert client.post("/scenarios", json=BTC_UP_10).status_code == 201
    assert client.post("/scenarios", json=BTC_UP_10).status_code == 409


@pytest.mark.parametrize(
    "bad_fields",
    [
        {"kind": "imaginary"},
        {"shocks": {}},
        {"shocks": {"BTC": -100}},
        {"shocks": {"BTC": 5, "btc": 6}},
        {"horizon_hours": 0},
        {"historical_date": "2026-11-21"},
        {"kind": "historical"},
    ],
)
def test_bad_scenario_is_422(client, bad_fields):
    assert client.post("/scenarios", json={**BTC_UP_10, **bad_fields}).status_code == 422


def test_bad_update_is_422(client):
    scenario_id = client.post("/scenarios", json=BTC_UP_10).json()["id"]
    assert client.patch(f"/scenarios/{scenario_id}", json={"kind": "historical"}).status_code == 422
    assert client.patch(f"/scenarios/{scenario_id}", json={"shocks": {"BTC": -150}}).status_code == 422
    assert client.patch(f"/scenarios/{scenario_id}", json={"name": None}).status_code == 422
