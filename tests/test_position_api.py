import pytest

STRATEGY = {
    "name": "TEST BTC Consistent Strangles",
    "provider": "Analytical Trader",
    "underlying": "BTC",
    "instrument_type": "options",
}

SHORT_CALL = {
    "symbol": "C-BTC-60400-281126",
    "underlying": "BTC",
    "contract_type": "call",
    "side": "short",
    "strike": 60400,
    "expiry": "2026-11-28T12:00:00Z",
    "quantity_lots": 125,
    "opened_at": "2026-11-27T12:00:00Z",
}

SHORT_PUT = {**SHORT_CALL, "symbol": "P-BTC-58600-281126",
             "contract_type": "put", "strike": 58600}


@pytest.fixture
def strategy_id(client):
    return client.post("/strategies", json=STRATEGY).json()["id"]


def test_add_and_read_position(client, strategy_id):
    created = client.post(f"/strategies/{strategy_id}/positions", json=SHORT_CALL)
    assert created.status_code == 201
    body = created.json()
    assert body["strategy_id"] == strategy_id
    assert body["strike"] == 60400
    assert body["quantity_lots"] == 125
    assert body["source"] == "published"
    assert body["closed_at"] is None

    fetched = client.get(f"/positions/{body['id']}")
    assert fetched.status_code == 200
    assert fetched.json() == body


def test_list_positions_of_a_strategy(client, strategy_id):
    client.post(f"/strategies/{strategy_id}/positions", json=SHORT_CALL)
    client.post(f"/strategies/{strategy_id}/positions", json=SHORT_PUT)

    listed = client.get(f"/strategies/{strategy_id}/positions").json()
    assert sorted(p["contract_type"] for p in listed) == ["call", "put"]

    puts = client.get(f"/strategies/{strategy_id}/positions",
                      params={"contract_type": "put"}).json()
    assert [p["strike"] for p in puts] == [58600]


def test_close_a_position_and_filter_open_ones(client, strategy_id):
    call_id = client.post(f"/strategies/{strategy_id}/positions", json=SHORT_CALL).json()["id"]
    client.post(f"/strategies/{strategy_id}/positions", json=SHORT_PUT)

    closed = client.patch(f"/positions/{call_id}",
                          json={"closed_at": "2026-11-28T12:00:00Z", "pnl_pct": -6.5})
    assert closed.status_code == 200
    assert closed.json()["pnl_pct"] == -6.5
    assert closed.json()["strike"] == 60400

    still_open = client.get(f"/strategies/{strategy_id}/positions",
                            params={"open_only": True}).json()
    assert [p["contract_type"] for p in still_open] == ["put"]


def test_delete_position(client, strategy_id):
    position_id = client.post(f"/strategies/{strategy_id}/positions", json=SHORT_CALL).json()["id"]
    assert client.delete(f"/positions/{position_id}").status_code == 204
    assert client.get(f"/positions/{position_id}").status_code == 404


def test_deleting_strategy_deletes_its_positions(client, strategy_id):
    position_id = client.post(f"/strategies/{strategy_id}/positions", json=SHORT_CALL).json()["id"]
    assert client.delete(f"/strategies/{strategy_id}").status_code == 204
    assert client.get(f"/positions/{position_id}").status_code == 404


def test_unknown_strategy_or_position_is_404(client):
    assert client.post("/strategies/999999999/positions", json=SHORT_CALL).status_code == 404
    assert client.get("/strategies/999999999/positions").status_code == 404
    assert client.get("/positions/999999999").status_code == 404
    assert client.patch("/positions/999999999", json={"pnl_pct": 1}).status_code == 404
    assert client.delete("/positions/999999999").status_code == 404


@pytest.mark.parametrize(
    "bad_fields",
    [
        {"contract_type": "swap"},
        {"side": "sideways"},
        {"quantity_lots": 0},
        {"strike": None},
        {"contract_type": "future"},
        {"closed_at": "2026-11-26T00:00:00Z"},
    ],
)
def test_bad_position_is_422(client, strategy_id, bad_fields):
    response = client.post(f"/strategies/{strategy_id}/positions",
                           json={**SHORT_CALL, **bad_fields})
    assert response.status_code == 422


def test_future_without_strike_is_fine(client, strategy_id):
    future = {**SHORT_CALL, "symbol": "BTCUSD", "contract_type": "future",
              "side": "long", "strike": None, "expiry": None}
    response = client.post(f"/strategies/{strategy_id}/positions", json=future)
    assert response.status_code == 201
    assert response.json()["strike"] is None


def test_bad_update_is_422(client, strategy_id):
    position_id = client.post(f"/strategies/{strategy_id}/positions", json=SHORT_CALL).json()["id"]
    assert client.patch(f"/positions/{position_id}",
                        json={"contract_type": "future"}).status_code == 422
    assert client.patch(f"/positions/{position_id}",
                        json={"closed_at": "2026-01-01T00:00:00Z"}).status_code == 422
    assert client.patch(f"/positions/{position_id}", json={"side": None}).status_code == 422
