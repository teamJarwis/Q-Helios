from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.account import Suggestion, _suggest
from app.api.delta import _place, delta_error, get_delta_client
from app.core import actions_log
from app.integrations import sltp
from app.integrations.delta_orders import DeltaClient
from app.integrations.suggest import futures
from app.schemas.base import RequestModel

router = APIRouter(prefix="/delta/sltp", tags=["Delta (demo account)"])


class SlTpRequest(RequestModel):
    symbol: str = Field(min_length=4, max_length=12)
    trail: bool = Field(default=False, description="Send the stop as Delta's own trailing stop (Delta moves it 24/7).")
    stop_price: float | None = Field(default=None, gt=0)
    take_profit_price: float | None = Field(default=None, gt=0)
    take_profit_lots: int | None = Field(default=None, gt=0, le=10_000)


class SlTpSend(SlTpRequest):
    confirm_token: str = Field(min_length=8, max_length=64)


class SlTpLine(BaseModel):
    kind: Literal["stop", "take_profit"]
    side: str
    lots: int
    price: float
    usd_if_filled: float
    gap_pct: float | None
    action: Literal["place", "replace"]
    cancels: list[str]


class SlTpPlan(BaseModel):
    symbol: str
    side: Literal["long", "short"]
    lots: int
    entry_price: float
    mark_price: float | None
    lines: list[SlTpLine]
    blockers: list[str]
    notes: list[str]
    can_send: bool
    confirm_token: str | None
    explanation: str


class SlTpSent(BaseModel):
    done: list[str]
    plan: SlTpPlan


EXPLAIN = ("Reduce-only orders on Delta's DEMO account: they can only close your position, never open or add to one. "
           "A new order is placed first and only then is the older one cancelled, so the position is never left "
           "unprotected. Nothing is sent until you press confirm. If the autopilot is on, it keeps a tighter stop than "
           "its rule but replaces a looser one, and it replaces a take-profit that differs from its style.")


def _build(body: SlTpRequest, client: DeltaClient) -> tuple[SlTpPlan, list[dict]]:
    sym = body.symbol.strip().upper()
    try:
        held = client.open_positions()
        p = next((x for x in futures(held) if x.symbol == sym), None)
        if p is None:
            raise HTTPException(status_code=404, detail=f"No open {sym} futures position on your demo account.")
        orders, mark = client.open_orders(), client.mark_price(sym)
    except RuntimeError as err:
        raise delta_error(err)
    out = sltp.plan(p, orders, mark, body.stop_price, body.take_profit_price, body.take_profit_lots, body.trail)
    todo = out.pop("todo")
    return SlTpPlan(**out, explanation=EXPLAIN), todo


@router.get("/suggest", response_model=list[Suggestion])
def suggest(client: DeltaClient = Depends(get_delta_client)):
    try:
        return _suggest(client)
    except RuntimeError as err:
        raise delta_error(err)


@router.post("/preview", response_model=SlTpPlan)
def preview(body: SlTpRequest, client: DeltaClient = Depends(get_delta_client)):
    plan, _ = _build(body, client)
    return plan


@router.post("/send", response_model=SlTpSent)
def send(body: SlTpSend, client: DeltaClient = Depends(get_delta_client)):
    plan, todo = _build(body, client)
    if plan.blockers:
        raise HTTPException(status_code=422, detail=" ".join(plan.blockers))
    if not plan.can_send or plan.confirm_token != body.confirm_token:
        raise HTTPException(status_code=409, detail="Delta changed since your preview (position, price or orders), so "
                                                    "nothing was sent. Preview again and check the new orders.")
    from app.api.delta import PartialSend
    why = f"Set by you on My Delta for {plan.symbol}" + "".join(
        f"; {'stop-loss' if l.kind == 'stop' else 'take-profit'} at {l.price:g}" for l in plan.lines)
    try:
        done = _place(todo, client)
    except PartialSend as err:
        actions_log.record("stop", "demo", err.done, why + " (Delta refused part way)")
        raise
    actions_log.record("stop", "demo", done, why)
    return SlTpSent(done=done, plan=plan)


class AutoRequest(RequestModel):
    tp_style: Literal["none", "short_term", "balanced", "aggressive"] = "balanced"
    trail: bool = False


class AutoLine(BaseModel):
    symbol: str
    status: Literal["placed", "kept", "skipped", "failed"]
    text: str
    done: list[str] = []


class AutoResult(BaseModel):
    lines: list[AutoLine]
    note: str


@router.post("/auto", response_model=AutoResult)
def protect_all(body: AutoRequest, client: DeltaClient = Depends(get_delta_client)):
    """One click: for every open futures position, place a stop-loss (and a take-profit) worked out from its own chart.
    A stop or take-profit already on Delta is kept (never loosened, never replaced)."""
    from app.api.delta import PartialSend

    try:
        ideas = _suggest(client)
        held, orders = client.open_positions(), client.open_orders()
    except RuntimeError as err:
        raise delta_error(err)
    positions = {p.symbol: p for p in futures(held)}
    out = []
    for s in ideas:
        p = positions.get(s["symbol"])
        if p is None:
            continue
        has_stop = bool(sltp._existing(orders, p.symbol, "sell" if p.size > 0 else "buy", "stop"))
        has_tp = bool(sltp._existing(orders, p.symbol, "sell" if p.size > 0 else "buy", "take_profit"))
        stop = None if has_stop else s["stop_price"]
        target = next((t for t in s["targets"] if t["style"] == body.tp_style), None)
        tp = None if (has_tp or target is None) else target["price"]
        tp_lots = int(target["lots"]) if target and tp is not None else None
        if stop is None and tp is None:
            why = ("a stop-loss and take-profit are already on Delta: kept as they are" if has_stop and has_tp else
                   "a stop-loss is already on Delta: kept as it is" if has_stop else
                   s["stop_why"] or "no stop could be worked out")
            out.append(AutoLine(symbol=p.symbol, status="kept" if has_stop else "skipped", text=why))
            continue
        mark = s["mark_price"]
        plan = sltp.plan(p, orders, mark, stop, tp, tp_lots, body.trail and stop is not None)
        todo = plan.pop("todo")
        if plan["blockers"]:
            out.append(AutoLine(symbol=p.symbol, status="skipped", text=" ".join(plan["blockers"])))
            continue
        try:
            done = _place(todo, client)
        except PartialSend as err:
            actions_log.record("stop", "demo", err.done, f"Protect my positions: {p.symbol} (Delta refused part way)")
            out.append(AutoLine(symbol=p.symbol, status="failed", text=str(err.detail), done=err.done))
            continue
        actions_log.record("stop", "demo", done, f"Protect my positions: {p.symbol}")
        extra = " A stop-loss was already there and was kept." if has_stop else ""
        out.append(AutoLine(symbol=p.symbol, status="placed", text=" ".join(done) + extra, done=done))
    if not out:
        return AutoResult(lines=[], note="No open futures positions on this demo account, so nothing was placed.")
    return AutoResult(lines=out, note="Reduce-only orders on Delta's demo account: they can only close a position. "
                                      "Existing stops and take-profits were kept, never loosened.")
