import os
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core import actions_log
from app.database.connection import get_db
from app.database.models import Subscription
from app.integrations import autopilot as ap
from app.schemas.autopilot import AutopilotCycle, AutopilotLine, AutopilotSettings, AutopilotStatus
from app.schemas.rule import RuleCheckRequest

router = APIRouter(prefix="/autopilot", tags=["Stop-loss autopilot (demo account)"])

NOTE = ("Demo account only. Reduce-only stop-loss and take-profit orders (they can only close a position), from your own rules; a "
        "fired Q-Helios rule decides the stop for the contracts you linked to its subscription, the default rule "
        "decides every other futures position. It never loosens a stop you set tighter, never touches other orders, "
        f"and makes at most {ap.MAX_ACTIONS_PER_HOUR} changes an hour. Every change is in the Daily brief.")


def _client():
    from app.api.delta import owner_client
    return owner_client()


def _owner() -> bool:
    from app.api.delta import owner_mode
    return owner_mode()


def client_dep():
    return _client()


def fired_for(settings: dict, db: Session) -> tuple[dict, list[str]]:
    from app.api.rules import check_rules

    out, notes = {}, []
    for link in settings.get("links") or []:
        sub = db.query(Subscription).filter_by(subscriber_id=link["subscriber_id"], strategy_id=link["strategy_id"]).first()
        if sub is None:
            notes.append(f"Link to subscriber {link['subscriber_id']} / strategy {link['strategy_id']}: no such "
                         f"subscription, so its contracts use the default rule.")
            continue
        checked = check_rules(RuleCheckRequest(subscriber_id=link["subscriber_id"]), db)
        hits = [r for r in checked.results if r.strategy_id == link["strategy_id"] and r.slider_pct is not None]
        if not hits:
            continue
        r = min(hits, key=lambda x: x.slider_pct)
        amount = float(sub.amount_usd)
        for sym in link["symbols"]:
            sym = sym.strip().upper()
            new = (amount, float(r.slider_pct), r.message)
            if sym not in out or new[0] * new[1] < out[sym][0] * out[sym][1]:
                out[sym] = new
    return out, notes


def run_cycle(db: Session, client, send: bool) -> AutopilotCycle:
    if not send:
        return _cycle(db, client, send=False)
    if not ap.CYCLE_LOCK.acquire(blocking=False):
        raise ap.CycleBusy()
    try:
        return _cycle(db, client, send=True)
    finally:
        ap.CYCLE_LOCK.release()


def _cycle(db: Session, client, send: bool) -> AutopilotCycle:
    from app.api.delta import _place

    settings = ap.load()
    held, orders = client.open_positions(), client.open_orders()
    syms = sorted({p.symbol for p in held if p.symbol.endswith("USD") and "-" not in p.symbol})
    marks = {s: client.mark_price(s) for s in syms}
    fired, notes = fired_for(settings, db)
    charts = {}
    tp_on = (settings.get("tp_style") or "none") != "none"
    if settings["default_kind"] == "swing_low" or tp_on:
        from app.integrations.take_profit import AGGRESSIVE_HOURS
        hours = max(int(settings["default_value"]) if settings["default_kind"] == "swing_low" else 0,
                    ap.ATR_HOURS, AGGRESSIVE_HOURS if tp_on else 0) + 1
        charts = {s: client.candles(s, hours) for s in syms if s not in fired or tp_on}
    lines = ap.plan_cycle(held, orders, marks, settings, fired, charts)
    done, out, whys = [], [], []
    for line in lines:
        if line.get("cancel"):
            if not send:
                out.append(AutopilotLine(symbol=line["symbol"], source=line["source"], action=line["action"], text=line["text"]))
                continue
            if ap.actions_left() < len(line["cancel"]):
                out.append(AutopilotLine(symbol=line["symbol"], source=line["source"], action="paused", text=line["text"] +
                                         f" Paused: {ap.MAX_ACTIONS_PER_HOUR} changes an hour reached; tried again later."))
                continue
            did = []
            try:
                for o in line["cancel"]:
                    client.cancel(o)
                    kind = "take-profit" if o.get("stop_order_type") == "take_profit_order" else "stop"
                    did.append(f"Cancelled leftover {kind} {o.get('id')} on {line['symbol']} (no open position).")
            except RuntimeError as err:
                out.append(AutopilotLine(symbol=line["symbol"], source=line["source"], action="failed",
                                         text=f"{err}. Done before the error: {' '.join(did) or 'nothing'}."))
            else:
                out.append(AutopilotLine(symbol=line["symbol"], source=line["source"], action="done", text=" ".join(did)))
            if did:
                ap.count_action(len(did))
                done += did
                whys.append(line["text"])
            continue
        plan = line.get("plan")
        if not send or plan is None:
            out.append(AutopilotLine(symbol=line["symbol"], source=line["source"], action=line["action"], text=line["text"]))
            continue
        need = 1 + len(plan["old"])
        if ap.actions_left() < need:
            out.append(AutopilotLine(symbol=line["symbol"], source=line["source"], action="paused", text=line["text"] +
                                     f" Paused: {ap.MAX_ACTIONS_PER_HOUR} changes an hour reached; tried again later."))
            continue
        try:
            did = _place([plan], client)
            ap.count_action(need)
            done += did
            whys.append(line["text"])
            out.append(AutopilotLine(symbol=line["symbol"], source=line["source"], action="done", text=" ".join(did)))
        except HTTPException as err:
            partial = getattr(err, "done", [])
            if partial:
                ap.count_action(len(partial))
                done += partial
                whys.append(line["text"])
            out.append(AutopilotLine(symbol=line["symbol"], source=line["source"], action="failed", text=str(err.detail)))
    if done:
        actions_log.record("autopilot", "demo", done, " ".join(whys))
    when = datetime.now(timezone.utc).isoformat()
    note = " ".join(notes) + (" " if notes else "") + (
        ("Dry run: nothing was sent." if not send else
         f"Sent to Delta's demo account by the autopilot: {len(done)} change(s)." if done else
         "Nothing was sent this cycle (see each line)."))
    return AutopilotCycle(at=when, sent=send, lines=out, done=done, note=note.strip())


def status() -> AutopilotStatus:
    from app.core import autopilot_loop

    s = ap.load()
    return AutopilotStatus(**{k: s[k] for k in ("enabled", "default_kind", "default_value", "trail_on_delta", "tp_style", "links",
                                                 "switched_off_reason", "changed_at")},
                           keys_configured=_owner(),
                           loop_running=autopilot_loop.running(), loop_note=autopilot_loop.NOT_STARTED,
                           every_s=autopilot_loop.EVERY_S,
                           actions_left_this_hour=ap.actions_left(), max_actions_per_hour=ap.MAX_ACTIONS_PER_HOUR,
                           last_run=ap.STATUS["last_run"], last_result=ap.STATUS["last_result"],
                           last_error=ap.STATUS.get("last_error"), note=NOTE)


@router.get("", response_model=AutopilotStatus)
def get_autopilot():
    return status()


@router.put("", response_model=AutopilotStatus)
def put_autopilot(body: AutopilotSettings, db: Session = Depends(get_db)):
    if body.enabled and not _owner():
        raise HTTPException(status_code=422, detail="The autopilot runs only on the site owner's own computer, with the "
                                                    "owner's demo key: it stays off here.")
    for link in body.links:
        if db.query(Subscription).filter_by(subscriber_id=link.subscriber_id, strategy_id=link.strategy_id).first() is None:
            raise HTTPException(status_code=422, detail=f"Subscriber {link.subscriber_id} isn't subscribed to strategy "
                                                        f"{link.strategy_id} in Q-Helios.")
    data = body.model_dump(exclude={"acknowledge"})
    data["links"] = [{**l, "symbols": [x.strip().upper() for x in l["symbols"]]} for l in data["links"]]
    data["switched_off_reason"] = None
    ap.save(data)
    return status()


@router.post("/dry-run", response_model=AutopilotCycle)
def dry_run(db: Session = Depends(get_db), client=Depends(client_dep)):
    from app.api.delta import delta_error
    try:
        return run_cycle(db, client, send=False)
    except RuntimeError as err:
        raise delta_error(err)


@router.post("/run-now", response_model=AutopilotCycle)
def run_now(db: Session = Depends(get_db), client=Depends(client_dep)):
    from app.api.delta import delta_error
    if not ap.load()["enabled"]:
        raise HTTPException(status_code=409, detail="The autopilot is off: switch it on first (or use the dry run).")
    try:
        result = run_cycle(db, client, send=True)
    except ap.CycleBusy:
        raise HTTPException(status_code=409, detail="A cycle is running right now (the every-minute loop): "
                                                    "nothing was sent. Look at its result below, or try again in a few seconds.")
    except RuntimeError as err:
        raise delta_error(err)
    ap.STATUS.update(last_run=result.at, last_result=result, errors_in_a_row=0)
    return result
