from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import sys

from app.core.response_cache import COMPUTE, CRASH_TEST, classify

ROLES = ("public", "provider", "delta")
RANK = {r: i for i, r in enumerate(ROLES)}
OPEN = ("/app", "/health", "/auth/status", "/demo/status")
DOCS = ("/docs", "/redoc", "/openapi.json")
DELTA_ONLY_READS = ("/risk-desk", "/delta", "/subscribers", "/subscriptions", "/survey/results", "/db-check", "/alerts",
                    "/brief", "/autopilot")
PUBLIC_POSTS = re.compile(r"^/(survey/answers|account/analyze|account/sltp/(preview|send))$")
PROVIDER = re.compile(r"^/provider/(check|sample\.csv)$")


INTERNAL_KEY = secrets.token_urlsafe(32)


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def configured_keys() -> list[tuple[str, str]]:
    out = []
    for part in os.environ.get("QH_API_KEYS", "").split(","):
        role, _, digest = part.strip().partition(":")
        if role in ROLES and re.fullmatch(r"[0-9a-f]{64}", digest or ""):
            out.append((role, digest))
    return out


def enabled() -> bool:
    return bool(configured_keys())


def role_for(key: str | None) -> str | None:
    if not key:
        return "public"
    if hmac.compare_digest(key, INTERNAL_KEY):
        return "delta"
    digest = _hash(key)
    found = None
    for role, h in configured_keys():
        if hmac.compare_digest(digest, h):
            found = role
    return found


def needed_role(method: str, path: str) -> str:
    if path.startswith(OPEN) or path.startswith(DOCS) or path == "/":
        return "public"
    if PROVIDER.match(path):
        return "provider"
    if method in ("GET", "HEAD"):
        return "delta" if path.startswith(DELTA_ONLY_READS) else "public"
    if method == "POST" and (COMPUTE.match(path) or PUBLIC_POSTS.match(path)):
        return "public"
    return "delta"


def _key_from(headers: dict[bytes, bytes]) -> str | None:
    auth = headers.get(b"authorization", b"").decode("latin-1")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip() or None
    return headers.get(b"x-api-key", b"").decode("latin-1").strip() or None


async def _deny(send, status: int, detail: str) -> None:
    body = json.dumps({"detail": detail}).encode()
    headers = [(b"content-type", b"application/json")]
    if status == 401:
        headers.append((b"www-authenticate", b"Bearer"))
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})


class AuthMiddleware:

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path, method = scope["path"], scope["method"]
        if path == "/auth/status":
            headers = dict((k.lower(), v) for k, v in scope.get("headers", []))
            role = role_for(_key_from(headers)) if enabled() else None
            body = {"enabled": enabled(), "role": role if enabled() else "delta",
                    "note": None if enabled() else "Access control is OFF (no QH_API_KEYS): fine on your own computer, "
                                                   "never on a shared server."}
            return await _send(send, body)
        if not enabled():
            return await self.app(scope, receive, send)
        headers = dict((k.lower(), v) for k, v in scope.get("headers", []))
        role = role_for(_key_from(headers))
        need = needed_role(method, path)
        replay = receive
        if need == "delta" and method == "POST" and CRASH_TEST.match(path):
            body, more = b"", True
            while more:
                message = await receive()
                body += message.get("body", b"")
                more = message.get("more_body", False)
            if classify(method, path, body) == "cache":
                need = "public"
            delivered = False

            async def replay():
                nonlocal delivered
                if not delivered:
                    delivered = True
                    return {"type": "http.request", "body": body, "more_body": False}
                return await receive()
        if role is None:
            return await _deny(send, 401, "That access key isn't valid.")
        if RANK[role] < RANK[need]:
            if role == "public":
                return await _deny(send, 401, f"This needs a {need} access key (sign in with the key button at the top).")
            return await _deny(send, 403, f"This needs a {need} access key; yours is a {role} key.")
        return await self.app(scope, replay, send)


async def _send(send, data) -> None:
    body = json.dumps(data).encode()
    await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/json")]})
    await send({"type": "http.response.body", "body": body})


def new_key(role: str, env_file) -> str:
    if role not in ROLES[1:]:
        raise SystemExit(f"role must be one of: {', '.join(ROLES[1:])}")
    key = f"qh_{role}_{secrets.token_urlsafe(24)}"
    entry = f"{role}:{_hash(key)}"
    lines = env_file.read_text(encoding="utf-8").splitlines() if env_file.exists() else []
    for i, line in enumerate(lines):
        if line.startswith("QH_API_KEYS="):
            current = line.split("=", 1)[1].strip()
            lines[i] = f"QH_API_KEYS={current + ',' if current else ''}{entry}"
            break
    else:
        lines.append(f"QH_API_KEYS={entry}")
    env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return key


if __name__ == "__main__":
    from pathlib import Path

    if len(sys.argv) != 3 or sys.argv[1] != "new":
        raise SystemExit("usage: python -m app.core.auth new delta|provider")
    env = Path(__file__).resolve().parents[2] / ".env.local"
    k = new_key(sys.argv[2], env)
    print(f"New {sys.argv[2]} key (shown only now; keep it somewhere safe):\n\n    {k}\n")
    print("Its hash was added to .env.local (QH_API_KEYS). Restart the server to use it.")
