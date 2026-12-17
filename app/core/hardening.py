from __future__ import annotations

import hmac
import json
import os
import threading
import time
from collections import defaultdict, deque

MAX_BODY_BYTES = 6_000_000
RATE_WRITE = 60
RATE_READ = 1200
WINDOW_S = 60.0


def _frame_ancestors() -> str:
    extra = os.environ.get("QH_FRAME_ANCESTORS", "").strip()
    return "'self'" + (f" {extra}" if extra else "")


def security_headers(path: str) -> list[tuple[bytes, bytes]]:
    headers = [(b"x-content-type-options", b"nosniff"), (b"referrer-policy", b"no-referrer"),
               (b"permissions-policy", b"camera=(), microphone=(), geolocation=()")]
    if path.startswith("/app"):
        csp = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
               f"connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors {_frame_ancestors()}")
        headers.append((b"content-security-policy", csp.encode()))
    return headers


ASSET_MAX_AGE_S = 31_536_000
FONT_MAX_AGE_S = 604_800


def cache_headers(path: str) -> list[tuple[bytes, bytes]]:
    if path.startswith("/app/assets/"):
        return [(b"cache-control", f"public, max-age={ASSET_MAX_AGE_S}, immutable".encode())]
    if path.startswith("/app/fonts/"):
        return [(b"cache-control", f"public, max-age={FONT_MAX_AGE_S}".encode())]
    if path == "/app" or path.startswith("/app/"):
        return [(b"cache-control", b"no-cache")]
    return []


class Limiter:
    def __init__(self) -> None:
        self.hits: dict[tuple[str, str], deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def allow(self, address: str, kind: str, limit: int, now: float | None = None) -> float | None:
        now = time.monotonic() if now is None else now
        with self.lock:
            q = self.hits[(address, kind)]
            while q and q[0] <= now - WINDOW_S:
                q.popleft()
            if len(q) >= limit:
                return max(1.0, q[0] + WINDOW_S - now)
            q.append(now)
            return None


LIMITER = Limiter()


def _is_internal(headers: dict[bytes, bytes]) -> bool:
    from app.core.auth import INTERNAL_KEY
    sent = headers.get(b"authorization", b"").decode("latin-1")
    return sent.lower().startswith("bearer ") and hmac.compare_digest(sent[7:].strip(), INTERNAL_KEY)


def _rate_limiting_on() -> bool:
    return os.environ.get("QH_RATE_LIMIT", "1").strip() not in ("0", "false", "off", "no")


async def _refuse(send, status: int, detail: str, extra=()) -> None:
    body = json.dumps({"detail": detail}).encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"), *extra]})
    await send({"type": "http.response.body", "body": body})


class HardeningMiddleware:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path, method = scope["path"], scope["method"]
        headers = dict((k.lower(), v) for k, v in scope.get("headers", []))
        try:
            declared = int(headers.get(b"content-length", b"0") or 0)
        except ValueError:
            declared = 0
        if declared > MAX_BODY_BYTES:
            return await _refuse(send, 413, f"Request too large (at most {MAX_BODY_BYTES // 1_000_000} MB).")

        if _rate_limiting_on() and not _is_internal(headers):
            address = scope.get("client")[0] if scope.get("client") else "unknown"
            write = method not in ("GET", "HEAD", "OPTIONS")
            wait = LIMITER.allow(address, "write" if write else "read", RATE_WRITE if write else RATE_READ)
            if wait is not None:
                return await _refuse(send, 429, "Too many requests from this address: try again in a minute.",
                                     [(b"retry-after", str(int(wait)).encode())])

        received = 0

        async def counted():
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > MAX_BODY_BYTES:
                raise ValueError("request body too large")
            return message

        extra = security_headers(path)
        cache = cache_headers(path)

        async def with_headers(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                has_cache = any(k.lower() == b"cache-control" for k, _ in headers)
                message = {**message, "headers": headers + extra + ([] if has_cache else cache)}
            await send(message)

        await self.app(scope, counted, with_headers)
