import logging

from fastapi import HTTPException

from app.api import account
from app.core import auth
from app.core.response_cache import classify
from app.schemas.delta import AccountRisk, AccountScenario, StopHealth

KEY, SECRET = "k3y-ABCDEFGHIJKLMNOP", "s3cret-QRSTUVWXYZ0123456789"
HEAD = {"x-delta-key": KEY, "x-delta-secret": SECRET}


def risk(env="demo"):
    return AccountRisk(account=env, legs=[], skipped=[], worst=AccountScenario(scenario_name="X", pnl_usd=-1.5, has_enough_data=True),
                       scenarios=[], note="n")


def fake_ok(monkeypatch, seen):
    class C:
        def __init__(self, key, secret, base_url):
            seen.append((key, secret, base_url))
            self.key, self.secret = key, secret

            class H:
                closed = False

                def close(self):
                    H.closed = True
            self.http = H()
    monkeypatch.setattr(account, "DeltaClient", C)
    monkeypatch.setattr(account, "account_risk", lambda c, db, env: risk(env))
    monkeypatch.setattr(account, "stop_health_for", lambda c, db, env: StopHealth(lines=[], note="s"))
    monkeypatch.setattr(account, "_suggest", lambda c: [])


def test_reads_with_the_traders_key_and_forgets_it(client, monkeypatch, caplog):
    seen = []
    fake_ok(monkeypatch, seen)
    caplog.set_level(logging.DEBUG)
    r = client.post("/account/analyze", json={"environment": "live"}, headers=HEAD)
    assert r.status_code == 200 and r.json()["risk"]["worst"]["pnl_usd"] == -1.5
    assert seen == [(KEY, SECRET, "https://api.india.delta.exchange")]
    assert KEY not in r.text and SECRET not in r.text and KEY not in caplog.text and SECRET not in caplog.text
    demo = client.post("/account/analyze", json={"environment": "demo"}, headers=HEAD)
    assert seen[-1][2] == "https://cdn-ind.testnet.deltaex.org" and demo.json()["environment"] == "demo"


def test_missing_or_odd_keys_are_refused_without_echoing_them(client, monkeypatch):
    fake_ok(monkeypatch, [])
    for headers in ({}, {"x-delta-key": KEY}, {"x-delta-key": "short", "x-delta-secret": "x"},
                    {"x-delta-key": KEY, "x-delta-secret": "has a space inside it"}):
        r = client.post("/account/analyze", json={"environment": "demo"}, headers=headers)
        assert r.status_code == 422 and "API key and secret" in r.text
        assert KEY not in r.text and "has a space" not in r.text


def test_bad_environment_is_refused_without_echoing_the_key(client, monkeypatch):
    fake_ok(monkeypatch, [])
    r = client.post("/account/analyze", json={"environment": "moon"}, headers=HEAD)
    assert r.status_code == 422 and KEY not in r.text and SECRET not in r.text


def test_delta_refusals_are_explained_and_never_echo_the_key(client, monkeypatch, caplog):
    fake_ok(monkeypatch, [])
    caplog.set_level(logging.DEBUG)

    def refuse(c, db, env):
        raise HTTPException(status_code=502, detail="Delta refused: your internet address (1.2.3.4) isn't on this "
                                                    "API key's whitelist. Add it. Nothing was sent.")
    monkeypatch.setattr(account, "account_risk", refuse)
    r = client.post("/account/analyze", json={"environment": "live"}, headers=HEAD)
    assert r.status_code == 502 and "1.2.3.4" in r.json()["detail"] and "own computer" in r.json()["detail"]
    assert KEY not in r.text and SECRET not in caplog.text

    def bad_key(c, db, env):
        raise HTTPException(status_code=502, detail="Delta refused GET /v2/positions/margined: {'code': 'invalid_api_key'}.")
    monkeypatch.setattr(account, "account_risk", bad_key)
    assert "didn't accept that key" in client.post("/account/analyze", json={"environment": "demo"}, headers=HEAD).json()["detail"]


def test_only_three_analyses_at_once(client, monkeypatch):
    fake_ok(monkeypatch, [])
    held = [account.SLOTS.acquire(blocking=False) for _ in range(3)]
    try:
        r = client.post("/account/analyze", json={"environment": "demo"}, headers=HEAD)
        assert r.status_code == 429 and KEY not in r.text
    finally:
        for ok in held:
            if ok:
                account.SLOTS.release()
    assert client.post("/account/analyze", json={"environment": "demo"}, headers=HEAD).status_code == 200


def test_open_to_traders_but_never_cached_or_recorded():
    assert auth.needed_role("POST", "/account/analyze") == "public"
    assert classify("POST", "/account/analyze", b'{"environment":"live"}') == "pass"
    from app.core import demo
    assert "/account" in demo.NOT_RECORDED


def visitor_fake(monkeypatch):
    from tests.test_autopilot import FakeDelta
    made = []

    class V(FakeDelta):
        def __init__(self, key, secret, base_url):
            super().__init__()
            self.key, self.secret, self.base_url = key, secret, base_url
            made.append(self)

            class H:
                def close(self):
                    pass
            self.http = H()
    monkeypatch.setattr(account, "DeltaClient", V)
    return made


def test_a_visitor_places_a_stop_and_take_profit_with_their_own_key(client, monkeypatch, caplog):
    made = visitor_fake(monkeypatch)
    caplog.set_level(logging.DEBUG)
    b = {"symbol": "BTCUSD", "stop_price": 48_000, "take_profit_price": 52_000}
    p = client.post("/account/sltp/preview", json=b, headers=HEAD).json()
    assert p["can_send"] and made[0].base_url == "https://cdn-ind.testnet.deltaex.org"
    r = client.post("/account/sltp/send", json={**b, "confirm_token": p["confirm_token"]}, headers=HEAD)
    assert r.status_code == 200 and len(r.json()["done"]) == 2
    placed = made[-1].placed
    assert [o["stop_order_type"] for o in placed] == ["stop_loss_order", "take_profit_order"] and all(o["reduce_only"] for o in placed)
    assert made[-1].key == "" and made[-1].secret == ""
    for text in (r.text, caplog.text):
        assert KEY not in text and SECRET not in text


def test_a_visitor_trailing_stop_is_delta_native(client, monkeypatch):
    made = visitor_fake(monkeypatch)
    b = {"symbol": "BTCUSD", "stop_price": 48_000, "trail": True}
    p = client.post("/account/sltp/preview", json=b, headers=HEAD).json()
    assert any("Trailing stop" in n for n in p["notes"])
    client.post("/account/sltp/send", json={**b, "confirm_token": p["confirm_token"]}, headers=HEAD)
    o = made[-1].placed[0]
    assert o["trail_amount"] == "-2000" and "stop_price" not in o


def test_visitor_endpoints_need_a_key_and_are_open_and_never_cached():
    assert auth.needed_role("POST", "/account/sltp/preview") == "public"
    assert auth.needed_role("POST", "/account/sltp/send") == "public"
    assert classify("POST", "/account/sltp/send", b"{}") == "pass"


def test_visitor_without_key_is_refused(client, monkeypatch):
    made = visitor_fake(monkeypatch)
    r = client.post("/account/sltp/preview", json={"symbol": "BTCUSD", "stop_price": 48_000})
    assert r.status_code == 422 and made == []


def test_server_address_is_reported(client, monkeypatch):
    import httpx

    class R:
        def json(self):
            return {"ip": "1.2.3.4"}
    monkeypatch.setattr(httpx, "get", lambda *a, **k: R())
    monkeypatch.setitem(account._ADDRESS, "value", None)
    assert client.get("/account/server-address").json()["address"] == "1.2.3.4"
