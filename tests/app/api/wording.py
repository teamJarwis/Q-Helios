from fastapi import APIRouter
from pydantic import BaseModel

from app.api import desk, drift, explain, label, marketplace, provider, survey

router = APIRouter(tags=["Wording"])


class Sentence(BaseModel):
    where: str
    shown_on: str
    text: str


class WordingRead(BaseModel):
    count: int
    sentences: list[Sentence]
    note: str


def all_sentences() -> list[Sentence]:
    s = [
        ("Risk label", "label on each strategy card / Delta embed", label.NOTE),
        ("Risk desk", "For Delta → Risk desk", desk.NOTE),
        ("Provider check", "For Delta → Provider check", provider.NOTE),
        ("Marketplace risk", "Marketplace page", marketplace.CAVEAT),
        ("Behaviour alarm", "every behaviour alarm text", drift.GUARDRAIL.strip()),
        ("Plain English (AI)", "'In plain English' box", explain.NOTE),
        ("Why each trade (AI)", "'Why each trade' tab", explain.TRADE_NOTE),
        ("Learned risk model", "How the AI works", explain.RISK_MODEL_NOTE),
        ("Market-type test", "How the AI works", explain.MARKET_TYPE_NOTE),
    ]
    s += [("AI guardrail", "'What the AI was given and how it was checked'", c) for c in explain.CHECKS]
    s += [("Trader survey", "Trader survey page", q) for q in survey.QUESTIONS.values()]
    s += [("Trader survey", "after sending", "Thank you: your answer was saved (no name or contact is kept).")]
    s += [("Fixed phrases", "plans, builder, leverage",
           "These are options, not advice: the choice is yours."),
          ("Fixed phrases", "builder, portfolio analysis", "Past returns are not a forecast."),
          ("Access", "pages that need a key", "This needs an access key: use the key button at the top.")]
    return [Sentence(where=w, shown_on=o, text=t) for w, o, t in s]


@router.get("/wording", response_model=WordingRead)
def wording():
    sentences = all_sentences()
    return WordingRead(count=len(sentences), sentences=sentences,
                       note="For legal review. Any change to one of these sentences in the code changes it here too.")
