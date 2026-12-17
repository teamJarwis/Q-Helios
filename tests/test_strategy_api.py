BTC_STRANGLES = {
    "name": "TEST BTC Consistent Strangles",
    "provider": "Analytical Trader",
    "underlying": "BTC",
    "instrument_type": "options",
    "style": "strangle",
    "leverage": 15,
    "tags": ["Options", "Strangle", "Low Volatility"],
    "subscribers": 692,
    "returns_7d_pct": 8.7,
    "drawdown_pct": 0,
    "worst_trade_pct": -6.5,
}


def test_create_and_read(client):
    created = client.post("/strategies", json=BTC_STRANGLES)
    assert created.status_code == 201
    body = created.json()
    assert body["id"] > 0
    assert body["name"] == "TEST BTC Consistent Strangles"
    assert body["worst_trade_pct"] == -6.5
    assert body["tags"] == ["Options", "Strangle", "Low Volatility"]

    fetched = client.get(f"/strategies/{body['id']}")
    assert fetched.status_code == 200
    assert fetched.json() == body


def test_list_and_filter(client):
    client.post("/strategies", json=BTC_STRANGLES)
    client.post("/strategies", json={**BTC_STRANGLES, "name": "TEST ETH Strangles",
                                     "underlying": "ETH"})
    client.post("/strategies", json={**BTC_STRANGLES, "name": "TEST XRP Directional",
                                     "underlying": "XRP", "instrument_type": "futures"})

    names = [s["name"] for s in client.get("/strategies").json()]
    assert {"TEST BTC Consistent Strangles", "TEST ETH Strangles",
            "TEST XRP Directional"} <= set(names)

    btc = client.get("/strategies", params={"underlying": "BTC"}).json()
    assert all(s["underlying"] == "BTC" for s in btc)

    futures = client.get("/strategies", params={"instrument_type": "futures"}).json()
    assert [s["name"] for s in futures if s["name"].startswith("TEST")] == ["TEST XRP Directional"]


def test_update_only_changes_sent_fields(client):
    strategy_id = client.post("/strategies", json=BTC_STRANGLES).json()["id"]

    updated = client.patch(f"/strategies/{strategy_id}", json={"subscribers": 747})
    assert updated.status_code == 200
    assert updated.json()["subscribers"] == 747
    assert updated.json()["provider"] == "Analytical Trader"


def test_delete(client):
    strategy_id = client.post("/strategies", json=BTC_STRANGLES).json()["id"]

    assert client.delete(f"/strategies/{strategy_id}").status_code == 204
    assert client.get(f"/strategies/{strategy_id}").status_code == 404


def test_missing_strategy_is_404(client):
    assert client.get("/strategies/999999999").status_code == 404
    assert client.patch("/strategies/999999999", json={"subscribers": 1}).status_code == 404
    assert client.delete("/strategies/999999999").status_code == 404


def test_duplicate_name_is_409(client):
    assert client.post("/strategies", json=BTC_STRANGLES).status_code == 201
    assert client.post("/strategies", json=BTC_STRANGLES).status_code == 409


def test_bad_input_is_422(client):
    bad_type = client.post("/strategies", json={**BTC_STRANGLES, "instrument_type": "stocks"})
    assert bad_type.status_code == 422

    missing_name = {k: v for k, v in BTC_STRANGLES.items() if k != "name"}
    assert client.post("/strategies", json=missing_name).status_code == 422

    negative_leverage = client.post("/strategies", json={**BTC_STRANGLES, "leverage": -2})
    assert negative_leverage.status_code == 422

    strategy_id = client.post("/strategies", json=BTC_STRANGLES).json()["id"]
    assert client.patch(f"/strategies/{strategy_id}", json={"name": None}).status_code == 422
