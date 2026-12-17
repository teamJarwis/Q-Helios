from __future__ import annotations

import json
import logging
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from app.core.response_cache import _canonical
from app.core.paths import STATE_DIR

log = logging.getLogger("q-helios")

SNAPSHOT_FILE = STATE_DIR / "demo_snapshot.json"
SAVE_EVERY_S = 5.0
SKIP = ("/app", "/docs", "/redoc", "/openapi.json", "/demo/status")
NOT_RECORDED = ("/delta/stop-loss", "/delta/live", "/delta/account-risk", "/alerts", "/db-check", "/status", "/health", "/autopilot", "/account", "/delta")
MAX_BYTES = 4_000_000


def _flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


def _key(method: str, path: str, query: str, body: bytes) -> str:
    return json.dumps([method, path, query, _canonical(body)])


class Snapshot:
    def __init__(self) -> None:
        self.answers: dict[str, dict] = {}
        self.saved_at: str | None = None
        self.dirty = False
        self.lock = threading.Lock()

    def load(self, path: Path = SNAPSHOT_FILE) -> None:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        self.answers, self.saved_at = data.get("answers", {}), data.get("saved_at")

    def save(self, path: Path = SNAPSHOT_FILE) -> None:
        with self.lock:
            if not self.dirty:
                return
            self.saved_at = datetime.now(timezone.utc).isoformat()
            text = json.dumps({"saved_at": self.saved_at, "answers": self.answers})
            self.dirty = False
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(path)

    def put(self, key: str, status: int, content_type: str, body: bytes) -> None:
        with self.lock:
            self.answers[key] = {"status": status, "type": content_type, "body": body.decode("utf-8")}
            self.dirty = True


SNAPSHOT = Snapshot()


def status() -> dict:
    return {"offline": _flag("QH_OFFLINE"), "recording": _flag("QH_DEMO_RECORD"),
            "saved_at": SNAPSHOT.saved_at, "answers": len(SNAPSHOT.answers)}


def _saver() -> None:
    while True:
        time.sleep(SAVE_EVERY_S)
        try:
            SNAPSHOT.save()
        except OSError:
            log.exception("could not save the demo snapshot")


def start() -> None:
    if _flag("QH_OFFLINE") or _flag("QH_DEMO_RECORD"):
        SNAPSHOT.load()
    if _flag("QH_DEMO_RECORD") and not _flag("QH_OFFLINE"):
        threading.Thread(target=_saver, name="qh-demo-recorder", daemon=True).start()
        log.info("demo recording on: answers go to %s", SNAPSHOT_FILE)
    if _flag("QH_OFFLINE"):
        log.info("OFFLINE demo: %d answers from %s (saved %s)", len(SNAPSHOT.answers), SNAPSHOT_FILE, SNAPSHOT.saved_at)


async def _send_json(send, status_code: int, data, extra=()) -> None:
    body = json.dumps(data).encode()
    await send({"type": "http.response.start", "status": status_code,
                "headers": [(b"content-type", b"application/json"), *extra]})
    await send({"type": "http.response.body", "body": body})


class DemoMiddleware:

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path, method = scope["path"], scope["method"]
        if path == "/demo/status":
            return await _send_json(send, 200, status())
        offline, recording = _flag("QH_OFFLINE"), _flag("QH_DEMO_RECORD")
        if path == "/" or path.startswith(SKIP) or not (offline or recording):
            return await self.app(scope, receive, send)

        body = b""
        if method not in ("GET", "HEAD"):
            more = True
            while more:
                message = await receive()
                body += message.get("body", b"")
                more = message.get("more_body", False)
        key = _key(method, path, scope.get("query_string", b"").decode("latin-1"), body)

        if offline and path in ("/db-check", "/status", "/health"):
            return await _send_json(send, 503, {"detail": "Offline demo: not connected to the database."})
        if offline:
            item = SNAPSHOT.answers.get(key)
            if item is not None:
                await send({"type": "http.response.start", "status": item["status"],
                            "headers": [(b"content-type", item["type"].encode()), (b"x-demo", b"snapshot")]})
                await send({"type": "http.response.body", "body": item["body"].encode("utf-8")})
                return
            if path.startswith("/delta"):
                why = "Offline demo: Delta can't be reached, so no stop can be checked or sent."
            elif method not in ("GET", "HEAD"):
                why = "Offline demo: this calculation wasn't recorded, and nothing can be saved while offline."
            else:
                why = "Offline demo: this page wasn't recorded. Click through it once online with QH_DEMO_RECORD=1."
            return await _send_json(send, 503, {"detail": why}, [(b"x-demo", b"missing")])

        delivered = False

        async def replay():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        start, parts = {}, []

        async def capture(message):
            if message["type"] == "http.response.start":
                start.update(message)
            elif message["type"] == "http.response.body":
                parts.append(message.get("body", b""))
            await send(message)

        await self.app(scope, replay, capture)
        content = b"".join(parts)
        headers = dict((k.lower(), v) for k, v in start.get("headers", []))
        kind = headers.get(b"content-type", b"").decode()
        if (start.get("status") == 200 and kind.startswith("application/json") and len(content) <= MAX_BYTES
                and not path.startswith(NOT_RECORDED)
                and (b"x-no-store" not in headers or key not in SNAPSHOT.answers)
                and (method == "GET" or _records_post(method, path, body))):
            SNAPSHOT.put(key, 200, kind, content)


def _records_post(method: str, path: str, body: bytes) -> bool:
    from app.core.response_cache import COMPUTE, CRASH_TEST

    return method == "POST" and bool(COMPUTE.match(path) or CRASH_TEST.match(path))
