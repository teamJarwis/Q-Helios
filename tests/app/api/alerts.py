from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.alerts import telegram
from app.database.connection import get_db

router = APIRouter(prefix="/alerts", tags=["Alerts"])


class AlertStatus(BaseModel):
    configured: bool
    note: str


class AlertPreview(BaseModel):
    on_now: list[str]
    already_sent: int
    would_send: list[str]


@router.get("/status", response_model=AlertStatus)
def status():
    ok = telegram.configured()
    return AlertStatus(configured=ok, note=(
        "Telegram alerts are on: new fired rules and 'changed' behaviour alarms reach your chat after each hourly refresh."
        if ok else "Telegram alerts are off. Add TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID to .env.local (steps on this page)."))


@router.get("/preview", response_model=AlertPreview)
def preview(db: Session = Depends(get_db)):
    now = telegram.current_alerts(db)
    sent = telegram.load_sent()
    would, _ = telegram.new_alerts(now, sent)
    return AlertPreview(on_now=list(now.values()), already_sent=len(sent & set(now)), would_send=would)


@router.post("/test")
def test_message():
    if not telegram.configured():
        raise HTTPException(status_code=503, detail="Telegram alerts are off: add TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID to .env.local.")
    try:
        telegram.send("Q-Helios test alert: your phone alerts work.")
    except Exception as err:
        raise HTTPException(status_code=502, detail=f"Couldn't send: {err}")
    return {"sent": True}
