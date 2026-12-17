import pytest
from fastapi import FastAPI, Response
from fastapi.testclient import TestClient

from app.core import demo


@pytest.fixture
def toy(tmp_path, monkeypatch):
    monkeypatch.setattr(demo, "SNAPSHOT_FILE", tmp_path / "snap.json")
    monkeypatch.setattr(demo, "SNAPSHOT", demo.Snapshot())
    calls = {"n": 0}
    app = FastAPI()

    @app.get("/things")
    def things(x: int = 1):
        calls["n"] += 1
        return {"x": x, "calls": calls["n"]}

    @app.post("/strategies/1/risk")
    def risk(body: dict):
        return {"risk": body.get("days")}

    @app.post("/rules")
    def create(body: dict):
        return {"made": True}

    @app.get("/explain/x")
    def explain_x(response: Response, good: int = 0):
        if not good:
            response.headers["x-no-store"] = "1"
        return {"good": good}

    @app.get("/delta/status")
    def delta_status():
        return {"configured": True}

    app.add_middleware(demo.DemoMiddleware)
    return TestClient(app), calls, tmp_path / "snap.json"


def test_off_by_default_nothing_recorded(toy, monkeypatch):
    client, calls, _ = toy
    monkeypatch.delenv("QH_DEMO_RECORD", raising=False)
    monkeypatch.delenv("QH_OFFLINE", raising=False)
    assert client.get("/things").json()["calls"] == 1
    assert demo.SNAPSHOT.answers == {}
    assert client.get("/demo/status").json()["offline"] is False


def test_record_then_replay_offline(toy, monkeypatch):
    client, calls, path = toy
    monkeypatch.setenv("QH_DEMO_RECORD", "1")
    client.get("/things?x=5")
    client.post("/strategies/1/risk", json={"days": 365, "a": 1})
    client.post("/rules", json={"name": "TEST rule"})
    assert len(demo.SNAPSHOT.answers) == 2
    demo.SNAPSHOT.save(path)

    monkeypatch.delenv("QH_DEMO_RECORD")
    monkeypatch.setenv("QH_OFFLINE", "1")
    demo.SNAPSHOT = demo.Snapshot()
    demo.SNAPSHOT.load(path)
    before = calls["n"]
    r = client.get("/things?x=5")
    assert r.status_code == 200 and r.json() == {"x": 5, "calls": 1} and r.headers["x-demo"] == "snapshot"
    assert calls["n"] == before
    assert client.post("/strategies/1/risk", json={"a": 1, "days": 365}).json() == {"risk": 365}
    assert client.get("/things?x=6").status_code == 503
    assert "nothing can be saved" in client.post("/rules", json={"name": "TEST"}).json()["detail"]
    assert client.get("/demo/status").json()["offline"] is True


def test_offline_never_claims_a_database_or_delta(toy, monkeypatch):
    client, _, _ = toy
    monkeypatch.setenv("QH_OFFLINE", "1")
    assert client.get("/db-check").status_code == 503
    assert client.get("/status").status_code == 503
    r = client.post("/delta/stop-loss/send", json={})
    assert r.status_code == 503 and "Delta can't be reached" in r.json()["detail"]


def test_snapshot_file_is_git_ignored():
    from pathlib import Path
    assert "data/demo_snapshot.json" in (Path(__file__).parents[1] / ".gitignore").read_text()


def test_stand_in_answer_recorded_only_when_nothing_better(toy, monkeypatch):
    client, _, _ = toy
    monkeypatch.setenv("QH_DEMO_RECORD", "1")
    client.get("/explain/x")
    key = next(iter(demo.SNAPSHOT.answers))
    assert '"good": 0' in demo.SNAPSHOT.answers[key]["body"].replace(":", ": ").replace(":  ", ": ")
    demo.SNAPSHOT.answers[key]["body"] = '{"good": 1}'
    client.get("/explain/x")
    assert demo.SNAPSHOT.answers[key]["body"] == '{"good": 1}'


def test_offline_root_still_sends_a_browser_to_the_page(monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app
    monkeypatch.setenv("QH_OFFLINE", "1")
    r = TestClient(app).get("/", headers={"accept": "text/html"}, follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/app/"
