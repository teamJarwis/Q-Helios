import pytest
from sqlalchemy.exc import OperationalError


@pytest.mark.parametrize("path, body", [
    ("/strategies", {"name": "   ", "provider": "Test", "underlying": "BTC", "instrument_type": "futures"}),
    ("/subscribers", {"name": "  "}),
    ("/scenarios", {"name": " ", "kind": "fixed", "shocks": {"BTC": 5}}),
])
def test_blank_names_are_refused(client, path, body):
    assert client.post(path, json=body).status_code == 422


def test_nan_and_infinity_are_refused(client):
    for raw in ('{"name": "TEST nan", "kind": "fixed", "shocks": {"BTC": NaN}}',
                '{"name": "TEST inf", "kind": "fixed", "shocks": {"BTC": Infinity}}'):
        r = client.post("/scenarios", content=raw, headers={"content-type": "application/json"})
        assert r.status_code == 422
    r = client.post("/portfolio/crash-test", content='{"holdings": [{"strategy_id": 1, "amount_usd": Infinity}]}',
                    headers={"content-type": "application/json"})
    assert r.status_code == 422


def test_unknown_fields_are_refused(client):
    r = client.post("/subscribers", json={"name": "TEST typo", "nmae": "x"})
    assert r.status_code == 422 and "nmae" in r.text
    sub = client.post("/subscribers", json={"name": "TEST typo"}).json()
    assert client.patch(f"/subscribers/{sub['id']}", json={"nmae": "x"}).status_code == 422


def test_names_are_trimmed(client):
    assert client.post("/subscribers", json={"name": "  TEST Trim  "}).json()["name"] == "TEST Trim"


@pytest.mark.parametrize("shocks, reason", [
    ({"BTC": 5000}, "too big"),
    ({"BTC": -100}, "impossible"),
    ({"B-TC": 5}, "letters and digits"),
    ({}, "at least one"),
])
def test_scenario_shocks_are_checked(client, shocks, reason):
    r = client.post("/scenarios", json={"name": "TEST bad shock", "kind": "fixed", "shocks": shocks})
    assert r.status_code == 422 and reason in r.text


def test_database_down_gives_503_not_500(monkeypatch):
    from fastapi.testclient import TestClient
    from app.api import scenarios
    from app.main import app

    def broken(*args, **kwargs):
        raise OperationalError("SELECT 1", {}, Exception("host secret-host.neon.tech unreachable"))
    monkeypatch.setattr(scenarios, "get_scenario_or_404", broken)
    with TestClient(app, raise_server_exceptions=False) as c:
        r = c.get("/scenarios/1")
    assert r.status_code == 503 and "neon.tech" not in r.text
