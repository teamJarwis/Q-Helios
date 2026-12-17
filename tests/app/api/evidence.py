from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.database.models import RiskCard, Strategy
from app.engines.runner import load_strategies
from app.evaluation import evidence as ev
from app.schemas.evidence import BacktestRead, EvidenceReport, HiddenWeeksRead, TodayGap

router = APIRouter(tags=["Evidence"])

METHOD = ("For every day of each strategy's published history: the result of its last 7 days (sum of the published "
          "results of trades that closed in them, close to what the Marketplace card shows) and the result of the next "
          "7 days. 'Looked fine' = the last 7 days showed 0% or better; a hidden bad week = the next 7 days then lost "
          "5% or more. Thresholds fixed before counting. 'Today' compares the card's 7-day return with Q-Helios' own "
          "crash test and VaR 99 (on a $1,000 stake; real margins differ).")


def _f(x):
    return None if x is None else float(x)


@router.get("/evidence", response_model=EvidenceReport)
def evidence(db: Session = Depends(get_db)):
    strategies = load_strategies(db, list(db.scalars(select(Strategy.id)).all()))
    per = []
    for s in strategies.values():
        h = ev.hidden_weeks(s.name, *ev.strategy_results(s))
        if h is None:
            continue
        day = None if h.worst_next_week_day is None else datetime.fromtimestamp(h.worst_next_week_day, timezone.utc)
        per.append(HiddenWeeksRead(strategy_id=s.id, strategy_name=s.name, trades=h.trades, days=h.days,
                                   looked_fine_days=h.looked_fine_days, hidden_bad_weeks=h.hidden_bad_weeks,
                                   worst_next_week_pct=h.worst_next_week_pct, worst_next_week_day=day))
    per.sort(key=lambda h: h.worst_next_week_pct if h.worst_next_week_pct is not None else 0)
    cards = {c.strategy_id: c for c in db.scalars(select(RiskCard)).all()}
    today = []
    for s in strategies.values():
        if s.returns_7d_pct is None or float(s.returns_7d_pct) < 0:
            continue
        c = cards.get(s.id)
        today.append(TodayGap(strategy_id=s.id, strategy_name=s.name, returns_7d_pct=_f(s.returns_7d_pct),
                              drawdown_pct=_f(s.drawdown_pct),
                              worst_scenario_loss_pct=_f(c.worst_scenario_loss_pct) if c else None,
                              var_99_pct=_f(c.var_99_pct) if c else None,
                              total_subscribed_usd=_f(s.total_subscribed_usd)))
    today.sort(key=lambda t: t.worst_scenario_loss_pct if t.worst_scenario_loss_pct is not None else 0)
    fine, bad = sum(h.looked_fine_days for h in per), sum(h.hidden_bad_weeks for h in per)
    return EvidenceReport(
        strategies=len(per), strategies_with_hidden_bad_week=sum(1 for h in per if h.hidden_bad_weeks),
        looked_fine_days=fine, hidden_bad_weeks=bad,
        hidden_share_pct=round(bad / fine * 100, 1) if fine else None, bad_week_pct=ev.BAD_WEEK_PCT,
        per_strategy=per, today=today, today_usd=round(sum(t.total_subscribed_usd or 0 for t in today), 2),
        hidden_subscribers=sum(strategies[h.strategy_id].subscribers or 0 for h in per if h.hidden_bad_weeks),
        hidden_usd=round(sum(float(strategies[h.strategy_id].total_subscribed_usd or 0) for h in per
                             if h.hidden_bad_weeks), 2),
        today_subscribers=sum(strategies[t.strategy_id].subscribers or 0 for t in today),
        method=METHOD)


BACKTEST_METHOD = ("On every day a strategy's card looked fine, Q-Helios' 1-in-100 day loss was worked out with only what "
                   "was known that day (its last 10 trades closed before it, a year of real 24 h moves before it). Warning "
                   "= that loss is 10% or worse; the card's own warning = a 7-day drawdown of 5% or more. Settings fixed "
                   "before the first run. The 1-in-100 day measures how big one bad day can be, not when a losing week starts.")


def _share(a: int, b: int) -> float | None:
    return round(a / b * 100, 1) if b else None


@router.get("/evidence/backtest", response_model=BacktestRead)
def backtest(db: Session = Depends(get_db)):
    rows = ev.run_backtest(db)
    tot = lambda k: sum(getattr(x, k) for x in rows)
    days, bad = tot("scored_days"), tot("bad_weeks")
    qw, qc, cw, cc = tot("qh_warned_days"), tot("qh_caught"), tot("card_warned_days"), tot("card_caught")
    after, without = _share(qc, qw), _share(bad - qc, days - qw)
    return BacktestRead(
        scored_days=days, bad_weeks=bad, qh_warned_days=qw, qh_caught=qc,
        qh_bad_after_warning_pct=after, qh_bad_without_warning_pct=without,
        card_warned_days=cw, card_caught=cc, card_bad_after_warning_pct=_share(cc, cw),
        card_bad_without_warning_pct=_share(bad - cc, days - cw),
        works=after is not None and without is not None and after > without, method=BACKTEST_METHOD)
