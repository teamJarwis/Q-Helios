from app.core import actions_log


def _real_strategy(client):
    return client.get("/strategies").json()[0]


def test_brief_for_a_subscriber_lists_only_their_strategies(client):
    s = _real_strategy(client)
    sub = client.post("/subscribers", json={"name": "TEST brief trader"}).json()["id"]
    client.post(f"/subscribers/{sub}/subscriptions", json={"strategy_id": s["id"], "amount_usd": 100})
    b = client.get("/brief", params={"hours": 168, "subscriber_id": sub}).json()
    assert b["subscriber"] == "TEST brief trader" and [x["strategy_id"] for x in b["strategies"]] == [s["id"]]
    assert b["hours"] == 168 and "Facts, not advice." in b["text"] and "IST" in b["text"]
    assert {m["coin"] for m in b["market"]} <= {"BTC", "ETH", "XRP", "SOL", "XAUT"}
    for n in b["strategies"]:
        assert (n["result_pct"] is None) == (n["trades_closed"] == 0)


def test_actions_sent_to_delta_appear_with_their_reason(client):
    actions_log.record("stop", "demo", ["Placed stop on BTCUSD at 46000 (order id 1)."], "TEST rule fired")
    b = client.get("/brief", params={"hours": 1}).json()
    [a] = b["actions"]
    assert a["kind"] == "stop" and "BTCUSD" in a["what"][0] and a["why"] == "TEST rule fired"
    assert "Sent to Delta:" in b["text"] and "why: TEST rule fired" in b["text"]
    assert "1 action(s) sent to Delta" in b["headline"]


def test_bad_input(client):
    assert client.get("/brief", params={"subscriber_id": 987654321}).status_code == 404
    assert client.get("/brief", params={"hours": 0}).status_code == 422
    assert client.get("/brief", params={"hours": 500}).status_code == 422


def test_telegram_off_means_no_send(client, monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    assert client.post("/alerts/brief").status_code == 503


def test_brief_is_never_cached_and_needs_the_delta_role():
    from app.core.auth import needed_role
    from app.core.response_cache import classify

    assert classify("GET", "/brief", b"") == "pass"
    assert needed_role("GET", "/brief") == "delta" and needed_role("POST", "/alerts/brief") == "delta"
