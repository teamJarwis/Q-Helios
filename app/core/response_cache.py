import json
import logging
import os
import re
import threading
import time
from collections import OrderedDict

log = logging.getLogger("q-helios.cache")

MAX_ENTRIES = 1000
MAX_BYTES = 4_000_000
NEVER = ("/health", "/db-check", "/status", "/docs", "/redoc", "/openapi.json", "/app", "/delta", "/explain/status", "/alerts",
         "/brief", "/autopilot", "/account")
COMPUTE = re.compile(r"^/(strategies/\d+/(risk|leverage)|portfolio/(crash-test|risk|what-if|builder)|rules/check|provider/check)$")
CRASH_TEST = re.compile(r"^/strategies/\d+/crash-test$")
SAVED_RESULTS_READERS = ("/crash-test-results", "/rules/check", "/subscribers/")
SCOPED_WRITES = (
    ("/survey/", ("/survey",)),
    ("/rules", ("/rules", "/subscribers")),
    ("/portfolios", ("/portfolios",)),
)


def write_scope(path: str) -> tuple[str, ...] | None:
    for prefix, clears in SCOPED_WRITES:
        if path.startswith(prefix):
            return clears
    return None
WATCH_EVERY_S = 2.0
CLEAR_EVERY_S = 3600.0
WARM_DELAY_S = 3.0


class ResponseCache:
    def __init__(self) -> None:
        self.enabled = os.getenv("QH_CACHE", "1") != "0"
        self._items: OrderedDict = OrderedDict()
        self._lock = threading.Lock()
        self.generation = 0
        self.hits = self.misses = 0

    def get(self, key):
        with self._lock:
            item = self._items.get(key)
            if item is not None:
                self._items.move_to_end(key)
                self.hits += 1
            else:
                self.misses += 1
            return item

    def put(self, key, item, generation: int) -> None:
        with self._lock:
            if generation != self.generation:
                return
            self._items[key] = item
            self._items.move_to_end(key)
            while len(self._items) > MAX_ENTRIES:
                self._items.popitem(last=False)

    def clear(self, prefixes: tuple[str, ...] | None = None) -> None:
        with self._lock:
            if prefixes is None:
                self._items.clear()
            else:
                for key in [k for k in self._items if k[1].startswith(prefixes)]:
                    del self._items[key]
            self.generation += 1

    def __len__(self) -> int:
        return len(self._items)


CACHE = ResponseCache()


def _canonical(body: bytes) -> str:
    if not body:
        return ""
    try:
        return json.dumps(json.loads(body), sort_keys=True, separators=(",", ":"))
    except ValueError:
        return body.decode("latin-1")


def classify(method: str, path: str, body: bytes) -> str:
    if path.startswith(NEVER) or method in ("HEAD", "OPTIONS"):
        return "pass"
    if method == "GET":
        return "cache"
    if method == "POST" and COMPUTE.match(path):
        return "cache"
    if method == "POST" and CRASH_TEST.match(path):
        try:
            saves = json.loads(body or b"{}").get("save", True)
        except (ValueError, AttributeError):
            saves = True
        return "write-results" if saves else "cache"
    return "write"


class ResponseCacheMiddleware:

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not CACHE.enabled:
            return await self.app(scope, receive, send)
        method, path = scope["method"], scope["path"]
        body = b""
        if method not in ("GET", "HEAD"):
            more = True
            while more:
                message = await receive()
                body += message.get("body", b"")
                more = message.get("more_body", False)
        kind = classify(method, path, body)

        delivered = False

        async def replay():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        if kind == "cache":
            key = (method, path, scope.get("query_string", b"").decode("latin-1"), _canonical(body))
            item = CACHE.get(key)
            if item is not None:
                status, headers, content = item
                await send({"type": "http.response.start", "status": status,
                            "headers": headers + [(b"x-cache", b"hit")]})
                await send({"type": "http.response.body", "body": content})
                return
            generation, start, parts = CACHE.generation, {}, []

            async def capture(message):
                if message["type"] == "http.response.start":
                    start.update(message)
                    message = {**message, "headers": list(message.get("headers", [])) + [(b"x-cache", b"miss")]}
                elif message["type"] == "http.response.body":
                    parts.append(message.get("body", b""))
                await send(message)

            await self.app(scope, replay, capture)
            content = b"".join(parts)
            no_store = any(k.lower() == b"x-no-store" for k, _ in start.get("headers", []))
            if start.get("status") == 200 and len(content) <= MAX_BYTES and not no_store:
                CACHE.put(key, (200, list(start.get("headers", [])), content), generation)
            return

        await self.app(scope, replay if method not in ("GET", "HEAD") else receive, send)
        if kind == "write":
            CACHE.clear(write_scope(path))
            WARMER.request()
        elif kind == "write-results":
            CACHE.clear(SAVED_RESULTS_READERS)



def warm_list(client) -> list[tuple[str, str, dict | None]]:
    strategies = client.get("/strategies?limit=200").json()
    subscribers = client.get("/subscribers").json()
    reqs = [("GET", p, None) for p in (
        "/scenarios?limit=500", "/risk-cards", "/marketplace/risk", "/accuracy", "/market-data/symbols",
        "/market-data/latest?symbol=BTCUSD", "/market-data/latest?symbol=ETHUSD", "/rules", "/portfolios", "/drift", "/evidence", "/evidence/backtest", "/risk-desk", "/label")]
    reqs.append(("POST", "/portfolio/builder", {"budget_usd": 1000, "max_share_pct": 50}))
    reqs.append(("POST", "/rules/check", {}))
    for s in strategies:
        i = s["id"]
        reqs += [("GET", f"/strategies/{i}/risk-card", None),
                 ("GET", f"/strategies/{i}/positions?limit=50&open_only=false", None),
                 ("GET", f"/strategies/{i}/drift", None),
                 ("GET", f"/crash-test-results?strategy_id={i}&latest_only=true&limit=200", None),
                 ("POST", f"/strategies/{i}/risk", {"horizon_hours": 24, "days": 365, "trades_to_test": 10}),
                 ("POST", f"/strategies/{i}/leverage", {"amount_usd": 1000, "levels": [0.5, 1, 2, 3, 5, 10]})]
    desk = client.get("/risk-desk").json()
    reqs += [("GET", f"/risk-desk/{d['scenario_id']}", None) for d in (desk.get("days", []) if isinstance(desk, dict) else [])]
    reqs += [("GET", f"/label/strategies/{s['id']}", None) for s in strategies]
    for sub in subscribers:
        reqs += [("GET", f"/subscribers/{sub['id']}", None), ("GET", f"/subscribers/{sub['id']}/report", None)]
    reqs += [("GET", "/explain/risk-model", None), ("GET", "/explain/market-type", None),
             ("GET", "/explain/option-premium", None)]
    reqs += [("GET", f"/explain/strategies/{s['id']}", None) for s in strategies]
    reqs += [("GET", f"/explain/strategies/{s['id']}/trades", None) for s in strategies]
    reqs += [("GET", f"/explain/strategies/{s['id']}/trades/{k}", None) for k in range(3) for s in strategies]
    return reqs


class Warmer:

    def __init__(self) -> None:
        self._wake = threading.Event()
        self._due = 0.0
        self.running = False
        self.last_warm_s: float | None = None

    def request(self, delay: float = WARM_DELAY_S) -> None:
        if self.running:
            self._due = time.monotonic() + delay
            self._wake.set()

    def start(self, app) -> None:
        if self.running or not CACHE.enabled:
            return
        self.running = True
        threading.Thread(target=self._loop, args=(app,), name="qh-cache-warmer", daemon=True).start()
        threading.Thread(target=_watch, name="qh-cache-watcher", daemon=True).start()
        self.request(0)

    def _loop(self, app) -> None:
        from fastapi.testclient import TestClient

        from app.core.auth import INTERNAL_KEY

        client = TestClient(app, headers={"authorization": f"Bearer {INTERNAL_KEY}"})
        while True:
            self._wake.wait()
            self._wake.clear()
            while time.monotonic() < self._due:
                time.sleep(max(0.0, self._due - time.monotonic()))
            generation, started = CACHE.generation, time.perf_counter()
            try:
                for method, path, body in warm_list(client):
                    if CACHE.generation != generation:
                        self._wake.set()
                        break
                    try:
                        client.request(method, path, json=body)
                    except Exception as err:
                        log.warning("pre-warming skipped %s %s: %s", method, path, str(err).strip().splitlines()[0][:200])
                else:
                    self.last_warm_s = time.perf_counter() - started
                    log.info("cache warmed: %d answers in %.1f s", len(CACHE), self.last_warm_s)
            except Exception:
                log.exception("cache pre-warming failed")


WARMER = Warmer()


def _stamp(path) -> tuple[float, str]:
    try:
        return path.stat().st_mtime, path.read_text()
    except OSError:
        return 0.0, ""


def _watch() -> None:
    from app.database.connection import CHANGE_STAMP
    from app.engines.runner import forget_prices
    from app.evaluation.check_accuracy import RESULTS_CSV

    me = str(os.getpid())
    seen_db, seen_csv, cleared_at = _stamp(CHANGE_STAMP)[0], _stamp(RESULTS_CSV)[0], time.monotonic()
    while True:
        time.sleep(WATCH_EVERY_S)
        db_time, db_text = _stamp(CHANGE_STAMP)
        csv_time = _stamp(RESULTS_CSV)[0]
        outside = db_time != seen_db and db_text.split(" ")[0] != me
        hourly = time.monotonic() - cleared_at > CLEAR_EVERY_S
        if outside or csv_time != seen_csv or hourly:
            if outside:
                forget_prices()
            CACHE.clear()
            WARMER.request()
            cleared_at = time.monotonic()
        seen_db, seen_csv = db_time, csv_time
