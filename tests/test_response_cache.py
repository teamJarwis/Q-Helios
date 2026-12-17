import os

import pytest
from fastapi import FastAPI, HTTPException, Response
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core import response_cache as rc
from app.core.response_cache import CACHE, ResponseCacheMiddleware, classify


@pytest.fixture
def cached():
    calls = {"n": 0}
    toy = FastAPI()
    toy.add_middleware(ResponseCacheMiddleware)

    @toy.get("/things")
    def things(q: str = ""):
        calls["n"] += 1
        return {"n": calls["n"], "q": q}

    @toy.get("/broken")
    def broken():
        calls["n"] += 1
        raise HTTPException(404, "no")

    @toy.post("/portfolio/risk")
    def risk(body: dict):
        calls["n"] += 1
        return {"n": calls["n"], "body": body}

    @toy.post("/strategies/{i}/crash-test")
    def crash(i: int, body: dict):
        calls["n"] += 1
        return {"n": calls["n"]}

    @toy.get("/crash-test-results")
    def results():
        calls["n"] += 1
        return {"n": calls["n"]}

    @toy.get("/maybe")
    def maybe(response: Response, ready: bool = False):
        calls["n"] += 1
        if not ready:
            response.headers["x-no-store"] = "1"
        return {"n": calls["n"]}

    @toy.post("/rules")
    def new_rule(body: dict):
        return {"ok": True}

    @toy.post("/scenarios")
    def new_scenario(body: dict):
        return {"ok": True}

    was = CACHE.enabled
    CACHE.enabled = True
    CACHE.clear()
    yield TestClient(toy), calls
    CACHE.clear()
    CACHE.enabled = was


def test_a_repeat_comes_from_memory(cached):
    client, calls = cached
    first, again = client.get("/things?q=a"), client.get("/things?q=a")
    assert first.headers["x-cache"] == "miss" and again.headers["x-cache"] == "hit"
    assert again.json() == first.json() and calls["n"] == 1
    assert client.get("/things?q=b").headers["x-cache"] == "miss"


def test_same_body_in_another_key_order_is_the_same_question(cached):
    client, calls = cached
    client.post("/portfolio/risk", json={"a": 1, "b": [1, 2]})
    r = client.post("/portfolio/risk", content=b'{"b":[1,2],"a":1}', headers={"content-type": "application/json"})
    assert r.headers["x-cache"] == "hit" and calls["n"] == 1
    assert client.post("/portfolio/risk", json={"a": 2, "b": [1, 2]}).headers["x-cache"] == "miss"


def test_errors_are_never_kept(cached):
    client, calls = cached
    assert client.get("/broken").status_code == 404
    assert client.get("/broken").status_code == 404 and calls["n"] == 2


def test_a_change_clears_the_memory(cached):
    client, calls = cached
    client.get("/things")
    client.post("/scenarios", json={"x": 1})
    assert client.get("/things").headers["x-cache"] == "miss"


def test_a_new_rule_clears_only_rule_pages(cached):
    client, calls = cached
    client.get("/things")
    client.post("/rules", json={"x": 1})
    assert client.get("/things").headers["x-cache"] == "hit"


def test_a_saved_crash_test_clears_only_saved_results(cached):
    client, calls = cached
    client.get("/things"), client.get("/crash-test-results")
    client.post("/strategies/1/crash-test", json={})
    assert client.get("/crash-test-results").headers["x-cache"] == "miss"
    assert client.get("/things").headers["x-cache"] == "hit"
    client.post("/strategies/1/crash-test", json={"save": False})
    assert client.post("/strategies/1/crash-test", json={"save": False}).headers["x-cache"] == "hit"


def test_an_answer_worked_out_during_a_clear_is_not_kept():
    CACHE.clear()
    old = CACHE.generation
    CACHE.clear()
    CACHE.put(("GET", "/x", "", ""), (200, [], b"{}"), old)
    assert CACHE.get(("GET", "/x", "", "")) is None


def test_what_is_kept_and_what_is_a_change():
    assert classify("GET", "/risk-cards", b"") == "cache"
    assert classify("GET", "/db-check", b"") == "pass" and classify("GET", "/app/", b"") == "pass"
    assert classify("POST", "/strategies/5/leverage", b"{}") == "cache"
    assert classify("POST", "/portfolio/builder", b"{}") == "cache"
    assert classify("POST", "/strategies/5/crash-test", b'{"save": false}') == "cache"
    assert classify("POST", "/strategies/5/crash-test", b"{}") == "write-results"
    for method, path in (("POST", "/rules"), ("PATCH", "/rules/3"), ("DELETE", "/portfolios/2"),
                         ("POST", "/scenarios/standard"), ("POST", "/strategies")):
        assert classify(method, path, b"{}") == "write"


def test_reading_sessions_skip_begin_and_rollback():
    from app.database.connection import ReadSessionLocal, SessionLocal

    read, write = ReadSessionLocal(), SessionLocal()
    try:
        assert read.get_bind().get_execution_options().get("isolation_level") == "AUTOCOMMIT"
        assert write.get_bind().get_execution_options().get("isolation_level") is None
    finally:
        read.close(), write.close()


def test_a_save_touches_the_change_stamp():
    from app.database.connection import CHANGE_STAMP, engine

    with engine.begin() as connection:
        connection.execute(text("SELECT 1"))
    assert CHANGE_STAMP.read_text().split(" ")[0] == str(os.getpid())


def test_the_pre_warm_list_matches_what_the_frontend_sends():
    src = rc.warm_list.__code__.co_consts
    text_ = " ".join(str(c) for c in src)
    assert "budget_usd" in text_ and "max_share_pct" in text_
    assert "open_only=false" in text_ and "latest_only=true" in text_


def test_answers_marked_no_store_are_not_kept(cached):
    client, calls = cached
    client.get("/maybe"), client.get("/maybe")
    assert calls["n"] == 2
    client.get("/maybe?ready=true")
    assert client.get("/maybe?ready=true").headers["x-cache"] == "hit" and calls["n"] == 3


def test_explanations_are_pre_written_last_and_status_never_kept():
    assert classify("GET", "/explain/status", b"") == "pass"
    assert classify("GET", "/explain/strategies/5", b"") == "cache"

    class Fake:
        def get(self, path):
            return type("R", (), {"json": lambda self: [{"id": 5}] if "strategies" in path else []})()
    reqs = rc.warm_list(Fake())
    explain = [r for r in reqs if r[1].startswith("/explain/")]
    assert reqs[-len(explain):] == explain
    assert [r[1] for r in explain] == ["/explain/risk-model", "/explain/market-type", "/explain/option-premium",
                                            "/explain/strategies/5", "/explain/strategies/5/trades",
                                       "/explain/strategies/5/trades/0", "/explain/strategies/5/trades/1",
                                       "/explain/strategies/5/trades/2"]


def test_small_changes_clear_only_the_pages_that_show_them():
    from app.core.response_cache import write_scope
    assert write_scope("/survey/answers") == ("/survey",)
    assert write_scope("/rules") == ("/rules", "/subscribers") and write_scope("/rules/12") == ("/rules", "/subscribers")
    assert write_scope("/portfolios/3") == ("/portfolios",)
    assert write_scope("/strategies") is None and write_scope("/scenarios/4") is None


def test_a_survey_answer_keeps_the_other_pages(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core import response_cache as rc
    monkeypatch.setattr(rc, "CACHE", rc.ResponseCache())
    rc.CACHE.enabled = True
    monkeypatch.setattr(rc.WARMER, "running", False)
    calls = {"risk": 0, "survey": 0}
    toy = FastAPI()

    @toy.get("/risk-cards")
    def cards():
        calls["risk"] += 1
        return {"n": calls["risk"]}

    @toy.get("/survey/results")
    def results():
        calls["survey"] += 1
        return {"n": calls["survey"]}

    @toy.post("/survey/answers")
    def answer():
        return {"ok": True}

    toy.add_middleware(rc.ResponseCacheMiddleware)
    c = TestClient(toy)
    c.get("/risk-cards"), c.get("/survey/results")
    c.post("/survey/answers", json={"a": 1})
    assert c.get("/risk-cards").headers["x-cache"] == "hit"
    assert c.get("/survey/results").headers["x-cache"] == "miss"


def test_one_failing_page_does_not_stop_the_prewarming(monkeypatch):
    import threading

    from fastapi import FastAPI

    from app.core import response_cache as rc
    toy = FastAPI()
    seen = []

    @toy.get("/a")
    def a():
        seen.append("a")
        return {}

    @toy.get("/broken")
    def broken():
        raise RuntimeError("XGBoost could not be loaded")

    @toy.get("/b")
    def b():
        seen.append("b")
        return {}

    monkeypatch.setattr(rc, "warm_list", lambda client: [("GET", "/a", None), ("GET", "/broken", None), ("GET", "/b", None)])
    w = rc.Warmer()
    w.running = True
    threading.Thread(target=w._loop, args=(toy,), daemon=True).start()
    w.request(0)
    for _ in range(100):
        if w.last_warm_s is not None:
            break
        threading.Event().wait(0.05)
    assert seen == ["a", "b"] and w.last_warm_s is not None
