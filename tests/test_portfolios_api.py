import pytest


def make_strategy(client, name):
    r = client.post("/strategies", json={"name": name, "provider": "TEST", "underlying": "QHTEST", "instrument_type": "futures"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


@pytest.fixture
def two(client):
    return make_strategy(client, "TESTQH portfolio A"), make_strategy(client, "TESTQH portfolio B")


def test_save_read_change_and_delete_a_portfolio(client, two):
    a, b = two
    r = client.post("/portfolios", json={"name": "TEST mix", "holdings": [
        {"strategy_id": a, "amount_usd": 300}, {"strategy_id": b, "amount_usd": 200, "stop_loss_pct": 20}]})
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["total_usd"] == 500 and [h["strategy_name"] for h in p["holdings"]] == ["TESTQH portfolio A", "TESTQH portfolio B"]
    assert p["holdings"][1]["stop_loss_pct"] == 20
    assert any(x["id"] == p["id"] for x in client.get("/portfolios").json())

    r = client.patch(f"/portfolios/{p['id']}", json={"holdings": [{"strategy_id": b, "amount_usd": 900}], "note": "after"})
    assert r.status_code == 200, r.text
    q = r.json()
    assert q["name"] == "TEST mix" and q["note"] == "after" and q["total_usd"] == 900 and len(q["holdings"]) == 1
    r = client.patch(f"/portfolios/{p['id']}", json={"holdings": [{"strategy_id": a, "amount_usd": 100}, {"strategy_id": b, "amount_usd": 100}]})
    assert r.status_code == 200 and r.json()["total_usd"] == 200

    assert client.delete(f"/portfolios/{p['id']}").status_code == 204
    assert client.get(f"/portfolios/{p['id']}").status_code == 404


def test_portfolio_input_checks(client, two):
    a, b = two
    ok = {"name": "TEST checks", "holdings": [{"strategy_id": a, "amount_usd": 100}]}
    assert client.post("/portfolios", json=ok).status_code == 201
    assert client.post("/portfolios", json=ok).status_code == 409
    assert client.post("/portfolios", json={**ok, "name": "TEST twice", "holdings": [
        {"strategy_id": a, "amount_usd": 1}, {"strategy_id": a, "amount_usd": 2}]}).status_code == 422
    assert client.post("/portfolios", json={**ok, "name": "TEST none", "holdings": []}).status_code == 422
    assert client.post("/portfolios", json={**ok, "name": "TEST stop", "holdings": [
        {"strategy_id": a, "amount_usd": 1, "stop_loss_pct": 99}]}).status_code == 422
    assert client.post("/portfolios", json={**ok, "name": "TEST zero", "holdings": [
        {"strategy_id": a, "amount_usd": 0}]}).status_code == 422
    assert client.post("/portfolios", json={**ok, "name": "TEST lost", "holdings": [
        {"strategy_id": 987654321, "amount_usd": 1}]}).status_code == 404
    pid = client.get("/portfolios").json()[-1]["id"]
    assert client.patch(f"/portfolios/{pid}", json={"name": None}).status_code == 422
    assert client.patch(f"/portfolios/{pid}", json={"colour": "red"}).status_code == 422
    assert client.patch("/portfolios/987654321", json={"note": "x"}).status_code == 404


def real_ids(client, n):
    ids = [s["id"] for s in client.get("/strategies?limit=200").json() if not s["name"].startswith("TEST")]
    if len(ids) < n:
        pytest.skip("needs the Marketplace strategies in the database")
    return ids[:n]


def test_analysis_measures_a_saved_portfolio(client):
    a, b = real_ids(client, 2)
    p = client.post("/portfolios", json={"name": "TEST analysed", "holdings": [
        {"strategy_id": a, "amount_usd": 400}, {"strategy_id": b, "amount_usd": 600, "stop_loss_pct": 30}]}).json()
    r = client.get(f"/portfolios/{p['id']}/analysis?include_other_strategies=false")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["portfolio"]["id"] == p["id"] and d["crash"]["total_invested_usd"] == 1000
    assert d["risk"]["has_enough_data"] and d["risk"]["es_99_usd"] <= d["risk"]["var_99_usd"] <= 0
    current = d["what_if"]["plans"][0]
    assert current["kind"] == "current" and {h["strategy_id"]: h["stop_loss_pct"] for h in current["holdings"]}[b] == 30
    assert {x["strategy_id"] for x in d["past_returns"]} == {a, b}
    known = [x for x in d["past_returns"] if x["past_return_30d_pct"] is not None]
    if len(known) == 2:
        expected = sum(amt * x["past_return_30d_pct"] / 100 for amt, x in zip([400, 600], d["past_returns"]))
        assert d["past_return_30d_usd"] == pytest.approx(expected, abs=0.02)
    assert client.get("/portfolios/987654321/analysis").status_code == 404


def test_builder_gives_a_frontier_and_respects_the_limit(client):
    ids = real_ids(client, 6)
    r = client.post("/portfolio/builder", json={"budget_usd": 2000, "strategy_ids": ids, "max_share_pct": 60, "points": 5})
    assert r.status_code == 200, r.text
    d = r.json()
    if not d["has_enough_data"]:
        pytest.skip(d["explanation"])
    pts = d["points"]
    assert pts and pts[0]["label"] in ("Lowest risk", "The only mix")
    for p in pts:
        assert sum(h["amount_usd"] for h in p["holdings"]) == pytest.approx(2000, abs=0.1)
        assert all(h["amount_usd"] <= 1200 + 0.1 for h in p["holdings"])
        assert p["within_limit"] is None
    assert all(x["es_99_usd"] >= y["es_99_usd"] and x["past_return_30d_usd"] < y["past_return_30d_usd"] for x, y in zip(pts, pts[1:]))
    assert "not a forecast" in d["explanation"] and "not advice" in d["explanation"]
    least = abs(min(pts[0]["es_99_usd"], 0))
    if 0 < least < 1:
        assert "loses less than $1" in d["explanation"]
    assert "loses $0 " not in d["explanation"] and "$0 of risk" not in d["explanation"]

    limit = (abs(pts[0]["es_99_usd"]) + abs(pts[-1]["es_99_usd"])) / 2 or 1
    d2 = client.post("/portfolio/builder", json={"budget_usd": 2000, "strategy_ids": ids, "max_share_pct": 60,
                                                 "points": 5, "max_loss_99_usd": limit}).json()
    best = d2["best_within_limit"]
    assert best and best["within_limit"] and -best["es_99_usd"] <= limit * 1.01 + 0.5
    assert all(p["within_limit"] == (-p["es_99_usd"] <= limit * 1.01 + 0.5) for p in d2["points"])


def test_builder_input_checks(client, two):
    a, b = two
    assert client.post("/portfolio/builder", json={"strategy_ids": [987654321]}).status_code == 404
    assert client.post("/portfolio/builder", json={"strategy_ids": [a, a]}).status_code == 422
    assert client.post("/portfolio/builder", json={"budget_usd": -5}).status_code == 422
    assert client.post("/portfolio/builder", json={"max_share_pct": 0}).status_code == 422
    d = client.post("/portfolio/builder", json={"strategy_ids": [a, b]}).json()
    assert d["has_enough_data"] is False and d["points"] == [] and set(map(int, d["left_out"])) == {a, b}
