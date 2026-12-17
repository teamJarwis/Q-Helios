from __future__ import annotations

import json
import os
from pathlib import Path

import httpx
from app.core.paths import STATE_DIR

SENT_FILE = STATE_DIR / "alerts_sent.json"
API = "https://api.telegram.org"
MAX_PER_RUN = 20


def configured() -> bool:
    return bool(os.getenv("TELEGRAM_BOT_TOKEN") and os.getenv("TELEGRAM_CHAT_ID"))


def send(text: str, client: httpx.Client | None = None) -> None:
    token, chat = os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"]
    c = client or httpx.Client(timeout=15)
    r = c.post(f"{API}/bot{token}/sendMessage", json={"chat_id": chat, "text": text, "disable_web_page_preview": True})
    if r.status_code != 200:
        raise RuntimeError(f"Telegram refused ({r.status_code}): {r.json().get('description', 'no reason given')}")


def current_alerts(db) -> dict[str, str]:
    from app.api.drift import all_drift
    from app.api.rules import check_rules
    from app.schemas.rule import RuleCheckRequest

    out = {}
    for r in check_rules(RuleCheckRequest(), db).results:
        if r.status == "triggered":
            out[f"rule|{r.rule_id}|{r.strategy_id}|{r.scenario_id}"] = f"Rule '{r.rule_name}' fired: {r.message}"
    for d in all_drift(db).strategies:
        if d.status == "changed":
            out[f"alarm|{d.strategy_id}"] = f"Behaviour alarm, {d.strategy_name}: {d.headline}"
    return out


def new_alerts(now: dict[str, str], sent: set[str]) -> tuple[list[str], set[str]]:
    fresh = [k for k in sorted(now) if k not in sent][:MAX_PER_RUN]
    return [now[k] for k in fresh], (sent & set(now)) | set(fresh)


def load_sent() -> set[str]:
    try:
        return set(json.loads(SENT_FILE.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return set()


def save_sent(keys: set[str]) -> None:
    from app.core.safe_write import write_text_atomic
    write_text_atomic(SENT_FILE, json.dumps(sorted(keys)))


def run(db, client: httpx.Client | None = None) -> list[str]:
    messages, keep = new_alerts(current_alerts(db), load_sent())
    for m in messages:
        send(m + "\n\n(Q-Helios: facts, not advice.)", client)
    save_sent(keep)
    return messages


def main() -> None:
    from app.database.connection import SessionLocal

    if not configured():
        print("Telegram alerts are off (no TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID in .env.local).")
        return
    with SessionLocal() as db:
        sent = run(db)
    print(f"Telegram: {len(sent)} new alert(s) sent." if sent else "Telegram: nothing new.")


if __name__ == "__main__":
    main()
