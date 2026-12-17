import time

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.ai import explain as ai
from app.ai.trades import trade_stories
from app.api.drift import strategy_drift
from app.api.risk import read_risk_card
from app.database.connection import get_db
from app.engines.runner import MarketCache, load_strategies
from app.schemas.explain import (
    ExplainResponse, ExplainStatus, RiskModelRead, TradeExplainResponse, TradeList, TradeSummary,
)

router = APIRouter(prefix="/explain", tags=["Plain-English explanations"])

CHECKS = [
    "one sentence per fact, each checked against its own fact",
    "no number that isn't in the fact, and none of the fact's numbers left out (rounding allowed)",
    "no advice or opinion words (should, recommend, safe, cautious, ...)",
    f"not empty and at most {ai.MAX_WORDS_PER_SENTENCE} words",
    "a sentence that fails twice is replaced by its fact, written by rules",
]
NOTE = ("Written by a language model running on this computer from Q-Helios' own numbers, which it can only "
        "reword. It is a description, not advice and not a forecast.")


@router.get("/status", response_model=ExplainStatus)
def explain_status():
    return ExplainStatus(**ai.model_status())


@router.get("/strategies/{strategy_id}", response_model=ExplainResponse)
def explain_strategy(strategy_id: int, response: Response, db: Session = Depends(get_db)):
    started = time.perf_counter()
    try:
        drift = strategy_drift(strategy_id, recent=10, db=db)
    except HTTPException:
        raise
    try:
        card = read_risk_card(strategy_id, db=db)
    except HTTPException:
        card = None
    facts = ai.facts_for(card, drift)
    answer = ai.explain(facts, ask=ai.ask_ollama)
    if answer["source"] == "rules" and answer["model"] is None:
        response.headers["x-no-store"] = "1"
    return ExplainResponse(strategy_id=strategy_id, strategy_name=drift.strategy_name, facts=facts, checks=CHECKS,
                           note=NOTE, took_ms=round((time.perf_counter() - started) * 1000, 1), **answer)


TRADE_NOTE = ("Delta's published result for each trade, next to Q-Helios' re-run of it with the coin's real move. "
              "Whether the move explains the result is decided by rules from those numbers (within the re-run's range "
              "± 0.25 pt = yes; same direction and within 1 pt or 35% = mostly); the language model only rewords. "
              "Re-runs come from the last accuracy check (python -m app.evaluation.check_accuracy).")
TRADES_SHOWN = 10


def _stories(strategy_id: int, db: Session, limit: int):
    strategy = load_strategies(db, [strategy_id]).get(strategy_id)
    if strategy is None:
        raise HTTPException(status_code=404, detail=f"Strategy {strategy_id} not found")
    cache = MarketCache(db, "1h")
    cache.preload({strategy.underlying})
    return strategy, trade_stories(strategy, cache, limit)


def _summary(t) -> TradeSummary:
    return TradeSummary(**{k: v for k, v in t.__dict__.items() if k != "facts"})


@router.get("/strategies/{strategy_id}/trades", response_model=TradeList)
def explain_trades(strategy_id: int, limit: int = Query(TRADES_SHOWN, ge=1, le=50), db: Session = Depends(get_db)):
    strategy, stories = _stories(strategy_id, db, limit)
    counts = {k: sum(t.explained == k for t in stories) for k in ("yes", "mostly", "no", "not re-run")}
    return TradeList(strategy_id=strategy.id, strategy_name=strategy.name, trades=[_summary(t) for t in stories],
                     counts=counts, note=TRADE_NOTE)


@router.get("/strategies/{strategy_id}/trades/{index}", response_model=TradeExplainResponse)
def explain_trade(strategy_id: int, index: int, response: Response, db: Session = Depends(get_db)):
    started = time.perf_counter()
    if not 0 <= index < 50:
        raise HTTPException(status_code=422, detail="index must be 0 (newest) to 49")
    strategy, stories = _stories(strategy_id, db, index + 1)
    if index >= len(stories):
        raise HTTPException(status_code=404, detail=f"{strategy.name} has only {len(stories)} finished trades")
    story = stories[index]
    answer = ai.explain(story.facts, ask=ai.ask_ollama)
    if answer["source"] == "rules" and answer["model"] is None:
        response.headers["x-no-store"] = "1"
    return TradeExplainResponse(strategy_id=strategy.id, strategy_name=strategy.name, facts=story.facts,
                                checks=CHECKS, note=NOTE + " " + TRADE_NOTE, trade=_summary(story),
                                took_ms=round((time.perf_counter() - started) * 1000, 1), **answer)


RISK_MODEL_NOTE = ("Learned risk model (XGBoost, app/ml/risk_model.py): will a strategy's next 5 trades lose overall? "
                   "Trained on the oldest 70% of moments across all strategies, scored on the newest 30% only. Settings "
                   "were fixed before the first run and not tuned after. Usable only if it beats each strategy's own "
                   "past loss rate (Brier score). Its warnings are never used to act or to recommend.")


@router.get("/risk-model", response_model=RiskModelRead)
def risk_model(db: Session = Depends(get_db)):
    from datetime import datetime, timezone

    from app.ml import risk_model as rm

    e = rm.evaluate(rm.all_points(db))
    if e is None:
        return RiskModelRead(available=False, reason="not enough trades to train and test", note=RISK_MODEL_NOTE)
    data = dict(e.__dict__, test_from=datetime.fromtimestamp(e.test_from, timezone.utc))
    return RiskModelRead(available=True, note=RISK_MODEL_NOTE, **data)


class MarketTypeStrategy(BaseModel):
    strategy_name: str
    test_trades: int
    model_brier: float | None
    baseline_brier: float | None
    usable: bool


class MarketTypeRead(BaseModel):
    strategies: int
    usable: int
    model_brier: float | None
    baseline_brier: float | None
    works: bool
    luck_p: float | None
    per_strategy: list[MarketTypeStrategy]
    note: str


MARKET_TYPE_NOTE = ("Market-type test (app/engines/regime.py): each trade's market when it opened (trending or choppy "
                    "over 7 days, volatile or calm over 24 h); a strategy's loss rate per type learned on its older 70% "
                    "of trades, scored on the newer 30% against its usual loss rate (Brier). Settings fixed before the "
                    "first run. Works only if it beats the usual loss rate over all strategies together.")


@router.get("/market-type", response_model=MarketTypeRead)
def market_type_test(db: Session = Depends(get_db)):
    from sqlalchemy import select

    from app.database.models import Strategy
    from app.engines import regime
    from app.engines.drift_runner import strategy_trades

    strategies = load_strategies(db, list(db.scalars(select(Strategy.id)).all()))
    cache = MarketCache(db, "1h")
    cache.preload({s.underlying for s in strategies.values()})
    results = [r for s in strategies.values() if (r := regime.strategy_regime(s.name, strategy_trades(s, cache)))]
    if not results:
        return MarketTypeRead(strategies=0, usable=0, model_brier=None, baseline_brier=None, works=False,
                              luck_p=None, per_strategy=[], note=MARKET_TYPE_NOTE)
    mb, bb = regime.pooled(results)
    return MarketTypeRead(
        strategies=len(results), usable=sum(r.usable for r in results), model_brier=round(mb, 4),
        baseline_brier=round(bb, 4), works=mb < bb, luck_p=regime.luck_test(results),
        per_strategy=[MarketTypeStrategy(strategy_name=r.strategy, test_trades=r.test, model_brier=r.model_brier,
                                         baseline_brier=r.baseline_brier, usable=r.usable) for r in results],
        note=MARKET_TYPE_NOTE)


class OptionPremiumRead(BaseModel):
    trades: int
    warned: int
    lost_pct_warned: float | None
    lost_pct_otherwise: float | None
    avg_roi_warned: float | None
    avg_roi_otherwise: float | None
    gap_pts: float | None
    luck_p: float | None
    alpha: float
    passes: bool
    has_enough_data: bool
    per_strategy: list[dict]
    note: str


OPTION_PREMIUM_NOTE = ("Test 5 (app/engines/premium.py, rules fixed before the first run in docs/test5_preregistration.md): "
                       "a trade that sells options is warned when the volatility it sold (IV) is below the market's real "
                       "volatility of the last 24 h. Passes only if warned trades lose more often with a luck test "
                       "p < 0.01 (0.05 ÷ 5, the fifth try). Result shown as it came out.")


@router.get("/option-premium", response_model=OptionPremiumRead)
def option_premium_test(db: Session = Depends(get_db)):
    from app.engines import premium
    from app.engines.premium_runner import sold_trades

    r = premium.evaluate(sold_trades(db))
    per = [{k: (float(v) if hasattr(v, "item") else v) for k, v in row.items()} for row in r.per_strategy]
    return OptionPremiumRead(**{**r.__dict__, "per_strategy": per}, alpha=premium.ALPHA, note=OPTION_PREMIUM_NOTE)
