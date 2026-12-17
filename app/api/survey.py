import threading
import time
from collections import Counter, defaultdict, deque
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.database.models import SurveyAnswer
from app.schemas.base import RequestModel

router = APIRouter(tags=["Survey"])

RATE_PER_HOUR = 20
LOOKED = Literal["returns", "drawdown", "win_rate", "subscribers", "worst_trade", "nothing"]
THREE = Literal["yes", "maybe", "no"]

QUESTIONS = {
    "experience": "How long have you been trading?",
    "uses_algo": "Have you subscribed to (or considered) an algo or copy-trading strategy?",
    "looked_at": "Which numbers did you (or would you) look at before subscribing?",
    "lost_after_good": "Have you lost money on a strategy that looked good when you joined?",
    "want_crash_test": "Would you want to see what a 10% market fall would cost you before subscribing?",
    "fall_together": "Would a warning that two of your strategies lose on the same day change what you pick?",
    "would_set_stop": "Would you set an automatic stop if the tool showed you where it would fire?",
    "label_clear": "After seeing a Q-Helios risk label: how clear was it? (1 = not at all, 5 = very)",
}


class SurveyIn(RequestModel):
    experience: Literal["none", "lt1", "1to3", "3plus"]
    uses_algo: Literal["yes", "considered", "no"]
    looked_at: list[LOOKED] = Field(default_factory=list, max_length=6)
    lost_after_good: Literal["yes", "no", "never"]
    want_crash_test: THREE
    fall_together: THREE
    would_set_stop: THREE
    label_clear: int | None = Field(None, ge=1, le=5)
    comment: str | None = Field(None, max_length=500)
    source: Literal["app", "event"] = "app"


class SurveySaved(BaseModel):
    id: int
    thanks: str


class SurveyResults(BaseModel):
    answers: int
    first_at: datetime | None
    last_at: datetime | None
    questions: dict[str, str]
    counts: dict[str, dict[str, int]]
    label_clear_avg: float | None
    comments: list[str]
    note: str


_recent: dict[str, deque] = defaultdict(deque)
_lock = threading.Lock()


def _allowed(address: str, now: float | None = None) -> bool:
    now = time.time() if now is None else now
    with _lock:
        q = _recent[address]
        while q and q[0] < now - 3600:
            q.popleft()
        if len(q) >= RATE_PER_HOUR:
            return False
        q.append(now)
        return True


@router.post("/survey/answers", response_model=SurveySaved, status_code=201)
def answer(body: SurveyIn, request: Request, db: Session = Depends(get_db)):
    if not _allowed(request.client.host if request.client else "unknown"):
        raise HTTPException(status_code=429, detail="Too many answers from this address in the last hour.")
    row = SurveyAnswer(**body.model_dump())
    db.add(row)
    db.flush()
    new_id = row.id
    db.commit()
    return SurveySaved(id=new_id, thanks="Thank you: your answer was saved (no name or contact is kept).")


@router.get("/survey/results", response_model=SurveyResults)
def results(db: Session = Depends(get_db)):
    rows = db.scalars(select(SurveyAnswer).order_by(SurveyAnswer.created_at)).all()
    counts: dict[str, dict[str, int]] = {}
    for k in ("experience", "uses_algo", "lost_after_good", "want_crash_test", "fall_together", "would_set_stop",
              "source"):
        counts[k] = dict(Counter(getattr(r, k) for r in rows))
    counts["looked_at"] = dict(Counter(x for r in rows for x in (r.looked_at or [])))
    counts["label_clear"] = dict(Counter(str(r.label_clear) for r in rows if r.label_clear is not None))
    clear = [r.label_clear for r in rows if r.label_clear is not None]
    return SurveyResults(
        answers=len(rows), first_at=rows[0].created_at if rows else None, last_at=rows[-1].created_at if rows else None,
        questions=QUESTIONS, counts=counts, label_clear_avg=round(sum(clear) / len(clear), 2) if clear else None,
        comments=[r.comment for r in rows if r.comment][-50:],
        note="Counts are answers, not verified people: the survey keeps no names, so one person could answer twice "
             f"(at most {RATE_PER_HOUR} answers per address per hour).")
