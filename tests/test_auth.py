import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core import auth


@pytest.fixture
def keys(monkeypatch, tmp_path):
    env = tmp_path / ".env.local"
    env.write_text("DATABASE_URL=postgresql://TEST\n", encoding="utf-8")
    delta, provider = auth.new_key("delta", env), auth.new_key("provider", env)
    line = [l for l in env.read_text().splitlines() if l.startswith("QH_API_KEYS=")][0]
    assert delta not in env.read_text() and provider not in env.read_text()
    assert "DATABASE_URL=postgresql://TEST" in env.read_text()
    monkeypatch.setenv("QH_API_KEYS", line.split("=", 1)[1])
    return delta, provider


@pytest.fixture
def toy():
    app = FastAPI()
    for path in ("/risk-cards", "/risk-desk", "/subscribers", "/label"):
        app.get(path)(lambda: {"ok": True})
    app.post("/strategies/1/risk")(lambda: {"ok": True})
    app.post("/provider/check")(lambda: {"ok": True})
    app.post("/rules")(lambda: {"ok": True})
    app.post("/survey/answers")(lambda: {"ok": True})
    app.post("/delta/stop-loss/send")(lambda: {"ok": True})
    app.add_middleware(auth.AuthMiddleware)
    return TestClient(app)


def test_off_without_keys(toy, monkeypatch):
    monkeypatch.delenv("QH_API_KEYS", raising=False)
    assert toy.post("/rules").status_code == 200
    st = toy.get("/auth/status").json()
    assert st["enabled"] is False and "OFF" in st["note"]


def test_public_can_read_and_calculate_but_not_change(toy, keys):
    assert toy.get("/risk-cards").status_code == 200
    assert toy.get("/label").status_code == 200
    assert toy.post("/strategies/1/risk").status_code == 200
    assert toy.post("/survey/answers").status_code == 200
    for method, path in (("GET", "/risk-desk"), ("GET", "/subscribers"), ("POST", "/rules"),
                         ("POST", "/provider/check"), ("POST", "/delta/stop-loss/send")):
        r = toy.request(method, path)
        assert r.status_code == 401 and "access key" in r.json()["detail"], path


def test_provider_key_only_opens_the_listing_check(toy, keys):
    _, provider = keys
    h = {"authorization": f"Bearer {provider}"}
    assert toy.post("/provider/check", headers=h).status_code == 200
    assert toy.post("/rules", headers=h).status_code == 403
    assert toy.get("/risk-desk", headers={"x-api-key": provider}).status_code == 403
    assert toy.get("/auth/status", headers=h).json()["role"] == "provider"


def test_delta_key_opens_everything(toy, keys):
    delta, _ = keys
    h = {"authorization": f"Bearer {delta}"}
    for method, path in (("GET", "/risk-desk"), ("POST", "/rules"), ("POST", "/delta/stop-loss/send"),
                         ("POST", "/provider/check")):
        assert toy.request(method, path, headers=h).status_code == 200, path


def test_wrong_key_is_refused(toy, keys):
    assert toy.get("/risk-cards", headers={"authorization": "Bearer qh_delta_TESTwrong"}).status_code == 401


def test_internal_warmer_key(toy, keys):
    assert toy.get("/risk-desk", headers={"authorization": f"Bearer {auth.INTERNAL_KEY}"}).status_code == 200


def test_rules_table():
    assert auth.needed_role("GET", "/strategies/1/risk-card") == "public"
    assert auth.needed_role("POST", "/strategies/1/crash-test") == "delta"
    assert auth.needed_role("GET", "/survey/results") == "delta"
    assert auth.needed_role("GET", "/app/index.html") == "public"


def test_crash_test_that_saves_nothing_is_public(keys):
    app = FastAPI()

    @app.post("/strategies/1/crash-test")
    def run(body: dict):
        return {"got": body}

    app.add_middleware(auth.AuthMiddleware)
    c = TestClient(app)
    r = c.post("/strategies/1/crash-test", json={"save": False, "x": 1})
    assert r.status_code == 200 and r.json() == {"got": {"save": False, "x": 1}}
    assert c.post("/strategies/1/crash-test", json={"save": True}).status_code == 401
