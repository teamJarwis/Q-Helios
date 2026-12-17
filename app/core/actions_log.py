import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from app.core.safe_write import write_text_atomic
from app.core.paths import STATE_DIR

LOG_FILE = STATE_DIR / "actions_log.json"
MAX_LINES = 500
_lock = threading.Lock()


def read() -> list[dict]:
    try:
        rows = json.loads(LOG_FILE.read_text(encoding="utf-8"))
        return rows if isinstance(rows, list) else []
    except (OSError, ValueError):
        return []


def record(kind: str, account: str, what: list[str], why: str) -> None:
    row = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "kind": kind, "account": account,
           "what": what, "why": why}
    with _lock:
        rows = (_read_or_set_aside() + [row])[-MAX_LINES:]
        write_text_atomic(LOG_FILE, json.dumps(rows, indent=1))


def _read_or_set_aside() -> list[dict]:
    try:
        text = LOG_FILE.read_text(encoding="utf-8")
    except OSError:
        return []
    try:
        rows = json.loads(text)
        if isinstance(rows, list):
            return rows
    except ValueError:
        pass
    LOG_FILE.replace(LOG_FILE.with_name(f"{LOG_FILE.stem}.corrupt-{int(time.time())}.json"))
    return []


def since(when: datetime) -> list[dict]:
    return [r for r in read() if datetime.fromisoformat(r["at"]) >= when]
