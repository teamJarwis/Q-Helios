from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core import actions_log
from app.database.connection import get_db
from app.database.models import Subscriber
from app.engines.runner import load_strategies, pick_trades

router = APIRouter(tags=["Daily brief"])

COINS = ("BTC", "ETH", "XRP", "SOL", "XAUT")
IST = ZoneInfo("Asia/Kolkata")


class CoinMove(BaseModel):
    coin: str
    from_price: float | None
    to_price: float | None
    move_pct: float | None


class StrategyNight(BaseModel):
    strategy_id: int
    strategy_name: str
    trades_closed: int
    result_pct: float | None = None
    alarm: str
    alarm_headline: str


class Action(BaseModel):
    at: datetime
    kind: str
    account: str
    what: list[str]
    why: str


class Brief(BaseModel):
    since: datetime
    until: datetime
    hours: int
    subscriber: str | None
    headline: str
    market: list[CoinMove]
    strategies: list[StrategyNight]
    rules_fired: list[str]
    actions: list[Action]
    text: str


def coin_moves(db: Session, since: datetime) -> list[CoinMove]:
    rows = db.execute(text("""
        SELECT symbol,
               (SELECT close FROM market_data b WHERE b.symbol = m.symbol AND b.interval = '1h' AND b.observed_at <= :since
                ORDER BY observed_at DESC LIMIT 1) AS before,
               (SELECT close FROM market_data b WHERE b.symbol = m.symbol AND b.interval = '1h'
                ORDER BY observed_at DESC LIMIT 1) AS now
        FROM (SELECT DISTINCT symbol FROM market_data WHERE interval = '1h' AND symbol = ANY(:symbols)) m
        ORDER BY symbol"""), {"since": since, "symbols": [c + "USD" for c in COINS]}).all()
    out = []
    for sym, before, now in rows:
        b, n = (float(before) if before is not None else None), (float(now) if now is not None else None)
        out.append(CoinMove(coin=sym.removesuffix("USD"), from_price=b, to_price=n,
                            move_pct=None if not b or n is None else round((n / b - 1) * 100, 2)))
    return out


def build_brief(db: Session, hours: int, subscriber_id: int | None, now: datetime | None = None) -> Brief:
    from app.api.drift import all_drift
    from app.api.rules import check_rules
    from app.schemas.rule import RuleCheckRequest

    until = now or datetime.now(timezone.utc)
    since = until - timedelta(hours=hours)
    who = None
    if subscriber_id is not None:
        sub = db.get(Subscriber, subscriber_id)
        if sub is None:
            raise HTTPException(status_code=404, detail=f"Subscriber {subscriber_id} not found")
        who = sub.name
        ids = [s.strategy_id for s in sub.subscriptions]
    else:
        ids = list(db.execute(text("SELECT id FROM strategies ORDER BY name")).scalars())
    strategies = load_strategies(db, ids)
    alarms = {d.strategy_id: d for d in all_drift(db).strategies}

    nights = []
    for s in sorted(strategies.values(), key=lambda s: s.name):
        closed = [p for p in s.positions if p.source == "published" and p.closed_at and p.pnl_pct is not None
                  and since <= p.closed_at <= until]
        trades, _ = pick_trades(closed, 10_000) if closed else ([], False)
        result = round(sum(float(t[0].pnl_pct) for t in trades), 2) if trades else None
        a = alarms.get(s.id)
        nights.append(StrategyNight(strategy_id=s.id, strategy_name=s.name, trades_closed=len(trades), result_pct=result,
                                    alarm=a.status if a else "no number", alarm_headline=a.headline if a else ""))

    checked = check_rules(RuleCheckRequest(subscriber_id=subscriber_id) if subscriber_id else RuleCheckRequest(), db)
    fired = [f"{r.rule_name}: {r.message}" for r in checked.results if r.status == "triggered" and r.strategy_id in strategies]
    actions = [Action(**r) for r in actions_log.since(since)]
    market = coin_moves(db, since)

    traded = [n for n in nights if n.trades_closed]
    changed = [n for n in nights if n.alarm == "changed"]
    moves = ", ".join(f"{m.coin} {m.move_pct:+.1f}%" for m in market if m.move_pct is not None) or "no price data"
    head = (f"Last {hours} h: {moves}. {len(traded)} of {len(nights)} strateg{'y' if len(nights) == 1 else 'ies'} closed "
            f"trades ({sum(n.trades_closed for n in traded)} in all). {len(fired)} rule(s) fired; "
            f"{len(changed)} behaviour alarm(s) on; {len(actions)} action(s) sent to Delta.")

    lines = [f"Q-Helios brief{f' for {who}' if who else ''}: {since.astimezone(IST):%d %b %H:%M} to "
             f"{until.astimezone(IST):%d %b %H:%M} IST", "", head, ""]
    if traded:
        lines.append("Trades closed:")
        lines += [f"  {n.strategy_name}: {n.trades_closed} trade(s), {n.result_pct:+.2f}% (Delta's results)" for n in traded]
    if changed:
        lines.append("Behaviour alarms:")
        lines += [f"  {n.strategy_name}: {n.alarm_headline}" for n in changed]
    if fired:
        lines.append("Rules fired:")
        lines += [f"  {f}" for f in fired[:10]]
    if actions:
        lines.append("Sent to Delta:")
        for a in actions:
            lines += [f"  {a.at.astimezone(IST):%d %b %H:%M} IST, {a.kind} ({a.account}): {w}" for w in a.what]
            lines.append(f"    why: {a.why}")
    lines += ["", "Facts, not advice."]
    return Brief(since=since, until=until, hours=hours, subscriber=who, headline=head, market=market, strategies=nights,
                 rules_fired=fired, actions=actions, text="\n".join(lines))


@router.get("/brief", response_model=Brief)
def daily_brief(hours: int = Query(24, ge=1, le=168), subscriber_id: int | None = Query(None, gt=0),
                db: Session = Depends(get_db)):
    return build_brief(db, hours, subscriber_id)


@router.post("/alerts/brief")
def send_brief(hours: int = Query(24, ge=1, le=168), subscriber_id: int | None = Query(None, gt=0),
               db: Session = Depends(get_db)):
    from app.alerts import telegram

    if not telegram.configured():
        raise HTTPException(status_code=503, detail="Telegram is off: add TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID to "
                                                    ".env.local (steps on the My Delta account page).")
    brief = build_brief(db, hours, subscriber_id)
    try:
        telegram.send(brief.text)
    except RuntimeError as err:
        raise HTTPException(status_code=502, detail=str(err))
    return {"sent": True, "headline": brief.headline}
