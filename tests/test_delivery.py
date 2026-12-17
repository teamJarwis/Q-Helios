from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.testclient import TestClient

import app.main as main
from app.core import auth, hardening
from app.core.response_cache import classify
from app.main import app

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"


def built_js() -> str:
    files = sorted((FRONTEND / "assets").glob("index-*.js"))
    assert files, "frontend not built"
    return "/app/assets/" + files[0].name



def test_compression_is_the_outermost_layer():
    assert app.user_middleware[0].cls is GZipMiddleware
    assert app.user_middleware[1].cls is hardening.HardeningMiddleware


def test_page_script_is_sent_compressed():
    r = TestClient(app).get(built_js(), headers={"accept-encoding": "gzip"})
    assert r.status_code == 200 and r.headers["content-encoding"] == "gzip"
    assert r.num_bytes_downloaded < len(r.content) / 2


def test_small_answers_and_fonts_are_not_compressed():
    c = TestClient(app)
    assert "content-encoding" not in c.get("/health", headers={"accept-encoding": "gzip"}).headers
    font = sorted((FRONTEND / "fonts").glob("*.woff2"))[0].name
    assert "content-encoding" not in c.get(f"/app/fonts/{font}", headers={"accept-encoding": "gzip"}).headers


def test_answer_without_gzip_support_is_plain():
    r = TestClient(app).get(built_js(), headers={"accept-encoding": "identity"})
    assert "content-encoding" not in r.headers



def test_cache_rules_by_path():
    rule = lambda p: dict(hardening.cache_headers(p)).get(b"cache-control", b"").decode()
    assert rule("/app/assets/index-AbC123.js") == "public, max-age=31536000, immutable"
    assert rule("/app/fonts/onest-latin.woff2") == "public, max-age=604800"
    assert rule("/app/") == "no-cache" and rule("/app") == "no-cache"
    assert rule("/strategies") == "" and rule("/apple") == ""


def test_real_files_get_their_rule():
    c = TestClient(app)
    assert "immutable" in c.get(built_js()).headers["cache-control"]
    assert c.get("/app/").headers["cache-control"] == "no-cache"
    assert "cache-control" not in c.get("/health").headers


def test_an_answer_that_sets_its_own_rule_keeps_it():
    toy = FastAPI()

    @toy.get("/app/assets/x.js")
    def x():
        from fastapi import Response
        return Response("x", headers={"cache-control": "no-store"})

    toy.add_middleware(hardening.HardeningMiddleware)
    r = TestClient(toy).get("/app/assets/x.js")
    assert r.headers.get_list("cache-control") == ["no-store"]



class FakeEngine:
    def __init__(self, fail=False):
        self.trips, self.fail = 0, fail

    def connect(self):
        engine = self

        class Conn:
            def __enter__(self):
                engine.trips += 1
                if engine.fail:
                    raise ConnectionError("no route to Neon")
                return self

            def __exit__(self, *a):
                return False

            def execute(self, _sql):
                class Row:
                    def scalar_one(self):
                        return "PostgreSQL 18.7 (fc890652) on aarch64-unknown-linux-gnu"
                return Row()
        return Conn()


@pytest.fixture
def fake_db(monkeypatch):
    monkeypatch.setattr(main, "_status", {"at": None, "answer": None})

    def use(fail=False):
        engine = FakeEngine(fail)
        monkeypatch.setattr(main, "read_engine", engine)
        return engine
    return use


def test_status_asks_the_database_at_most_every_30_seconds(fake_db, monkeypatch):
    engine = fake_db()
    clock = {"t": 1000.0}
    monkeypatch.setattr(main.time, "monotonic", lambda: clock["t"])
    c = TestClient(app)
    first = c.get("/status").json()
    assert first["database"] == "ok" and first["postgres_version"] == "PostgreSQL 18.7 (fc890652)" and first["age_s"] == 0
    clock["t"] += 29
    again = c.get("/status").json()
    assert engine.trips == 1 and again["age_s"] == 29
    clock["t"] += 1
    c.get("/status")
    assert engine.trips == 2


def test_status_says_unreachable_without_details(fake_db):
    fake_db(fail=True)
    r = TestClient(app).get("/status")
    assert r.status_code == 200 and r.json()["database"] == "unreachable"
    assert "Neon" not in r.text


def test_status_is_public_and_never_kept_by_the_answer_cache():
    assert auth.needed_role("GET", "/status") == "public"
    assert classify("GET", "/status", b"") == "pass"


def test_page_uses_status_not_db_check():
    source = (Path(__file__).resolve().parents[1] / "frontend-react" / "src" / "App.jsx").read_text()
    assert 'api("/status")' in source and 'api("/db-check")' not in source
