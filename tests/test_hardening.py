from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core import hardening


def toy():
    app = FastAPI()
    app.get("/app/x")(lambda: {"ok": True})
    app.get("/things")(lambda: {"ok": True})
    app.post("/calc")(lambda: {"ok": True})
    app.add_middleware(hardening.HardeningMiddleware)
    return TestClient(app)


def test_security_headers(monkeypatch):
    monkeypatch.setenv("QH_FRAME_ANCESTORS", "https://www.delta.exchange")
    r = toy().get("/app/x")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["referrer-policy"] == "no-referrer"
    csp = r.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "frame-ancestors 'self' https://www.delta.exchange" in csp
    assert "content-security-policy" not in toy().get("/things").headers


def test_too_big_body_refused():
    r = toy().post("/calc", content=b"x" * (hardening.MAX_BODY_BYTES + 1), headers={"content-type": "text/plain"})
    assert r.status_code == 413


def test_rate_limit(monkeypatch):
    monkeypatch.setenv("QH_RATE_LIMIT", "1")
    monkeypatch.setattr(hardening, "LIMITER", hardening.Limiter())
    monkeypatch.setattr(hardening, "RATE_WRITE", 3)
    c = toy()
    assert [c.post("/calc").status_code for _ in range(4)] == [200, 200, 200, 429]
    r = c.post("/calc")
    assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1
    assert c.get("/things").status_code == 200


def test_limiter_window():
    lim = hardening.Limiter()
    assert lim.allow("TEST", "write", 1, now=0.0) is None
    assert lim.allow("TEST", "write", 1, now=10.0) is not None
    assert lim.allow("TEST", "write", 1, now=61.0) is None


def test_the_servers_own_prewarmer_is_never_rate_limited(monkeypatch):
    from app.core.auth import INTERNAL_KEY
    monkeypatch.setenv("QH_RATE_LIMIT", "1")
    monkeypatch.setattr(hardening, "LIMITER", hardening.Limiter())
    monkeypatch.setattr(hardening, "RATE_WRITE", 2)
    c = toy()
    inside = {"authorization": f"Bearer {INTERNAL_KEY}"}
    assert [c.post("/calc", headers=inside).status_code for _ in range(5)] == [200] * 5
    outside = {"authorization": "Bearer not-the-internal-key"}
    assert [c.post("/calc", headers=outside).status_code for _ in range(3)] == [200, 200, 429]
