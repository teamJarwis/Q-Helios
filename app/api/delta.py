import hashlib
import json
import os

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.core import actions_log
from app.database.connection import get_db
from sqlalchemy import or_

from app.database.models import Rule, Strategy, Subscription
from app.integrations.delta_orders import (
    LIVE_URL, TESTNET_URL, DeltaClient, futures_pnl, plan_changes, stop_distance, stop_orders, stops_by_symbol,
)
from app.schemas.delta import (
    LIVE_PHRASE, AccountLeg, AccountRisk, AccountScenario, DeltaPositionRead, DeltaStatus, HedgeOrderRead,
    StopHealth, StopHealthLine, GuardPlan, GuardRequest, GuardSend, GuardSent, HedgePlan, HedgeRequest, HedgeSend, HedgeSent, LiveStatus,
    LiveStopLossSend, StopLossPlan, StopLossRequest, StopLossSend, StopLossSent, StopOrderRead,
)
from app.schemas.rule import RuleCheckRequest

router = APIRouter(prefix="/delta", tags=["Delta (demo account)"])


def owner_mode() -> bool:
    """The settings-file key (the site owner's own demo account) is used only on the owner's own computer, never on a
    hosted server (Railway) and never when QH_DELTA_OWNER_KEY=0."""
    hosted = any(os.getenv(v) for v in ("RAILWAY_ENVIRONMENT", "VERCEL", "RENDER", "FLY_APP_NAME", "QH_HOSTED"))
    return (bool(os.getenv("DELTA_API_KEY") and os.getenv("DELTA_API_SECRET")) and not hosted
            and os.getenv("QH_DELTA_OWNER_KEY", "1").strip() not in ("0", "off", "false", "no"))


def my_delta_owner_fallback() -> bool:
    """My Delta is for visitors: it uses the owner's settings-file key only if QH_MY_DELTA_OWNER_FALLBACK=1 (off)."""
    return owner_mode() and os.getenv("QH_MY_DELTA_OWNER_FALLBACK", "0").strip() in ("1", "on", "true", "yes")


def owner_client() -> DeltaClient:
    if not owner_mode():
        raise HTTPException(status_code=403, detail="This needs the site owner's own Delta key, which is only used on the "
                                                    "owner's computer.")
    return DeltaClient(os.environ["DELTA_API_KEY"], os.environ["DELTA_API_SECRET"], TESTNET_URL)


def _visitor_key(request: Request | None) -> tuple[str, str]:
    if request is None:
        return "", ""
    return (request.headers.get("x-delta-key") or "").strip(), (request.headers.get("x-delta-secret") or "").strip()


def get_delta_client(request: Request):
    key, secret = _visitor_key(request)
    if key or secret:
        if not (8 <= len(key) <= 128 and 8 <= len(secret) <= 256) or any(c.isspace() for c in key + secret):
            raise HTTPException(status_code=422, detail="Enter your Delta API key and secret (no spaces).")
        client = DeltaClient(key, secret, TESTNET_URL)
        del key, secret
        try:
            yield client
        finally:
            client.key = client.secret = ""
            client.http.close()
        return
    if my_delta_owner_fallback():
        yield owner_client()
        return
    raise HTTPException(status_code=401, detail="Connect your Delta demo key first: press \"Connect my demo key\" and paste "
                                                "your API key and secret. They are used for your request only, never saved.")


def delta_error(err: Exception) -> HTTPException:
    text = str(err)
    if "ip_not_whitelisted" in text:
        ip = text.split("'client_ip': '")[-1].split("'")[0] if "client_ip" in text else "your new one"
        return HTTPException(status_code=502, detail=(
            f"Delta refused: your internet address ({ip}) isn't on this API key's whitelist. Add it on Delta's API "
            f"keys page (person icon > API Keys > edit), then try again. Nothing was sent."))
    low = text.lower()
    if "signature mismatch" in low or "invalid_signature" in low:
        return HTTPException(status_code=502, detail=(
            "Delta recognised the API key but not the secret: they don't belong together, or the secret was copied wrong. "
            "Create a new key on Delta, copy the key and its secret straight away (the secret is shown only once) and "
            "paste both again. Nothing was sent."))
    if "invalid_api_key" in low:
        return HTTPException(status_code=502, detail=(
            "Delta doesn't know this API key: check it was copied fully, and that it is a demo key "
            "(made on demo.delta.exchange). Nothing was sent."))
    return HTTPException(status_code=502, detail=f"{text}. Nothing was sent.")


@router.get("/status", response_model=DeltaStatus)
def delta_status(request: Request):
    visitor = all(_visitor_key(request))
    ok = visitor or my_delta_owner_fallback()
    return DeltaStatus(configured=ok, note=(
        "Using the Delta demo key you entered: it reads your account and, when you confirm, places orders there."
        if visitor else "Using the site owner's own demo key (this computer only)." if ok else
        "Connect your Delta demo key to use these tools: it is used for your requests only, never saved."))


@router.get("/positions", response_model=list[DeltaPositionRead])
def delta_positions(client: DeltaClient = Depends(get_delta_client)):
    try:
        held = client.open_positions()
    except RuntimeError as err:
        raise delta_error(err)
    return [DeltaPositionRead(product_id=p.product_id, symbol=p.symbol, size=p.size, entry_price=p.entry_price,
                              liquidation_price=p.liquidation_price) for p in held]


def why_nothing_fired(db: Session, subscriber_id: int, strategy: Strategy, reasons: list[str] | None = None) -> str:
    rules = db.query(Rule).filter(Rule.action == "stop_loss",
                                  or_(Rule.subscriber_id == subscriber_id, Rule.subscriber_id.is_(None)),
                                  or_(Rule.strategy_id == strategy.id, Rule.strategy_id.is_(None))).all()
    if not rules:
        return (f"This subscriber has no stop_loss rule for {strategy.name}, so there's nothing to put on Delta. "
                f"Make one on the Rules page first.")
    on = [r for r in rules if r.enabled]
    if not on:
        names = ", ".join(f"'{r.name}'" for r in rules)
        return (f"This subscriber's stop_loss rule for {strategy.name} is switched off ({names}), so it isn't "
                f"checked. Switch it on on the Rules page if you want it used.")
    why = " ".join(reasons or [])
    return (f"None of this subscriber's switched-on stop_loss rules fired for {strategy.name}, "
            f"so there's nothing to put on Delta." + (f" {why}" if why else "") +
            " Your Delta positions were read fine; a stop is only built when a rule fires.")


def build_plan(body: StopLossRequest, db: Session, client: DeltaClient,
               account: str = "demo") -> tuple[StopLossPlan, list[dict]]:
    from app.api.rules import check_rules

    strategy = db.get(Strategy, body.strategy_id)
    if strategy is None:
        raise HTTPException(status_code=404, detail=f"Strategy {body.strategy_id} not found")
    subscription = db.query(Subscription).filter_by(subscriber_id=body.subscriber_id,
                                                    strategy_id=strategy.id).first()
    if subscription is None:
        raise HTTPException(status_code=422, detail=f"Subscriber {body.subscriber_id} isn't subscribed to "
                                                    f"{strategy.name} in Q-Helios.")
    amount = float(subscription.amount_usd)
    checked = check_rules(RuleCheckRequest(subscriber_id=body.subscriber_id), db)
    fired = [r for r in checked.results if r.strategy_id == strategy.id and r.slider_pct is not None]
    if not fired:
        reasons = [r.message for r in checked.results if r.strategy_id == strategy.id and r.message]
        reasons += [n for n in checked.not_tested if strategy.name in n]
        raise HTTPException(status_code=422, detail=why_nothing_fired(db, body.subscriber_id, strategy, reasons))
    rule = min(fired, key=lambda r: r.slider_pct)
    try:
        held = {p.symbol: p for p in client.open_positions()}
        missing = [s for s in body.symbols if s not in held]
        if missing:
            raise HTTPException(status_code=422, detail=f"Not open on your Delta {account} account: {', '.join(missing)}.")
        try:
            orders = stop_orders([held[s] for s in body.symbols], amount, rule.slider_pct)
        except ValueError as err:
            raise HTTPException(status_code=422, detail=f"Can't build the orders: {err}")
        marks = {o["product_symbol"]: client.mark_price(o["product_symbol"]) for o in orders}
        plans = plan_changes(orders, client.open_orders(), marks)
    except RuntimeError as err:
        raise delta_error(err)

    rows, blockers = [], []
    for p in plans:
        o = p["order"]
        sym = o["product_symbol"]
        held = {**o, "stop_price": p["old"][0].get("stop_price")} if p["action"] == "keep" else o
        where, gap = stop_distance(held, marks[sym]) if marks.get(sym) else (None, None)
        text = (f"{o['side'].capitalize()} {o['size']} {sym} if its mark price reaches {o['stop_price']} "
                f"(its share of the loss: ${o['_allowed_loss_usd']:,.2f}).")
        if o["_beyond_liquidation"]:
            blockers.append(f"{sym}: Delta liquidates this position at {o['_liquidation_price']:g}, before the stop "
                            f"is reached, so it would never fire. Lower the slider or the amount, or add margin.")
        if where == "passed":
            blockers.append(f"{sym}: the price ({marks[sym]:g}) is already past this stop, so it would close the "
                            f"position at once. Close it yourself in Delta, or choose a bigger slider.")
        elif where == "near":
            text += f" Only {gap:.2f}% from today's price: a normal hour's move can reach it."
        elif where == "ok":
            text += f" The price must move {gap:.2f}% against you to reach it."
        text += {"keep": " Already in Delta: nothing to send.",
                 "replace": f" Will cancel {len(p['old'])} older stop(s) on this position first.",
                 "place": " No stop there yet: will place it."}[p["action"]]
        if p["action"] == "keep":
            held_at = float(p["old"][0].get("stop_price") or 0)
            if abs(held_at - float(o["stop_price"])) > 1e-9:
                text += (f" Delta holds it at {held_at:g}, closer to today's price than the {o['stop_price']} "
                         f"asked: it fires sooner, with a smaller loss than you allowed.")
        rows.append(StopOrderRead(
            symbol=sym, side=o["side"], size=o["size"], stop_price=float(o["stop_price"]),
            allowed_loss_usd=o["_allowed_loss_usd"], mark_price=marks.get(sym), distance_pct=gap, distance=where,
            liquidation_price=o["_liquidation_price"], beyond_liquidation=o["_beyond_liquidation"],
            action=p["action"], cancels=[] if p["action"] == "keep" else [str(x.get("id")) for x in p["old"]], text=text))
    todo = [p for p in plans if p["action"] != "keep"]
    fingerprint = json.dumps([[p["action"], p["order"]["product_id"], p["order"]["side"], p["order"]["size"],
                               p["order"]["stop_price"], sorted(str(x.get("id")) for x in p["old"])] for p in todo],
                             sort_keys=True)
    seed = f"{body.subscriber_id}|{strategy.id}|{fingerprint}"
    token = hashlib.sha256((seed if account == "demo" else f"live|{seed}").encode()).hexdigest()[:24]
    can_send = bool(todo) and not blockers
    plan = StopLossPlan(
        subscriber_id=body.subscriber_id, strategy_id=strategy.id, strategy_name=strategy.name,
        rule_message=rule.message, slider_pct=rule.slider_pct, amount_usd=amount,
        max_loss_usd=round(amount * rule.slider_pct / 100, 2), orders=rows, can_send=can_send,
        nothing_to_send=not todo, blockers=blockers, confirm_token=token if can_send else None, account=account,
        explanation=(f"Your rule fired, so a {rule.slider_pct:g}% stop on ${amount:,.0f} allows at most "
                     f"${amount * rule.slider_pct / 100:,.2f} of loss, shared by the positions you named. Orders are "
                     f"reduce-only (they can only close a position) and go to Delta's "
                     f"{'DEMO account only' if account == 'demo' else 'REAL account (real money)'}, and only "
                     f"when you press confirm (or by the stop-loss autopilot, if you switched it on)."))
    return plan, todo


@router.post("/stop-loss/preview", response_model=StopLossPlan)
def stop_loss_preview(body: StopLossRequest, db: Session = Depends(get_db),
                      client: DeltaClient = Depends(get_delta_client)):
    plan, _ = build_plan(body, db, client)
    return plan


@router.post("/stop-loss/send", response_model=StopLossSent)
def stop_loss_send(body: StopLossSend, db: Session = Depends(get_db),
                   client: DeltaClient = Depends(get_delta_client)):
    request = StopLossRequest(subscriber_id=body.subscriber_id, strategy_id=body.strategy_id, symbols=body.symbols)
    plan, todo = build_plan(request, db, client)
    if plan.blockers:
        raise HTTPException(status_code=422, detail="Not sent: " + " ".join(plan.blockers))
    if plan.nothing_to_send:
        return StopLossSent(done=["Everything is already in place: nothing sent."], plan=plan)
    if plan.confirm_token != body.confirm_token:
        raise HTTPException(status_code=409, detail="Delta changed since your preview (price, positions or orders), "
                                                    "so nothing was sent. Preview again and check the new orders.")
    try:
        done = _place(todo, client)
    except PartialSend as err:
        actions_log.record("stop", plan.account, err.done, plan.rule_message + " (Delta refused part way)")
        raise
    actions_log.record("stop", plan.account, done, plan.rule_message)
    return StopLossSent(done=done, plan=plan)


class PartialSend(HTTPException):

    def __init__(self, detail: str, done: list[str]):
        super().__init__(status_code=502, detail=detail)
        self.done = done


def _cancel_line(old: dict, p: dict) -> str:
    what = "take-profit" if old.get("stop_order_type") == "take_profit_order" else "stop"
    return f"Cancelled older {what} {old.get('id')} on {old.get('product_symbol', p['order']['product_symbol'])}."


def _placed_line(p: dict, result: dict) -> str:
    stored = (result.get("result") or {}).get("stop_price")
    if "trail_amount" in p["order"]:
        return (f"Placed Delta's trailing stop on {p['order']['product_symbol']}, "
                f"{abs(float(p['order']['trail_amount'])):g} behind the price"
                f"{f' (now at {float(stored):g})' if stored else ''} (order id {result.get('result', {}).get('id')}).")
    what = "take-profit" if p["order"].get("stop_order_type") == "take_profit_order" else "stop"
    line = (f"Placed {what} on {p['order']['product_symbol']} at {p['order']['stop_price']} "
            f"(order id {result.get('result', {}).get('id')}).")
    if stored is not None and abs(float(stored) - float(p["order"]["stop_price"])) > 1e-9:
        line += (f" Delta stored it at {float(stored):g} instead, closer to today's price: it fires "
                 f"sooner, with a smaller loss than you allowed.")
    return line


def _place(todo: list[dict], client: DeltaClient) -> list[str]:
    done: list[str] = []
    try:
        for p in todo:
            try:
                result = client.place(p["order"])
            except RuntimeError as err:
                if not p["old"] or not str(err).startswith("Delta refused"):
                    raise
                for old in p["old"]:
                    client.cancel(old)
                    done.append(_cancel_line(old, p))
                try:
                    result = client.place(p["order"])
                except RuntimeError as err:
                    raise RuntimeError(f"{err}. {p['order']['product_symbol']} now has NO stop: the old one was "
                                       f"cancelled and Delta refused the new one. Set one in Delta now") from None
                done.append(_placed_line(p, result))
                continue
            done.append(_placed_line(p, result))
            for old in p["old"]:
                client.cancel(old)
                done.append(_cancel_line(old, p))
    except RuntimeError as err:
        raise PartialSend(f"Delta refused part way: {err}. Done before the error: "
                          f"{' '.join(done) or 'nothing'}. Check your orders in Delta.", done)
    return done



COINS = {"BTC", "ETH", "XRP", "SOL", "XAUT"}


def legs_from_delta(held) -> tuple[list, list[str]]:
    from datetime import datetime, timezone
    from decimal import Decimal

    from app.data_sources.delta import parse_expiry
    from app.database.models import Position

    now = datetime.now(timezone.utc).replace(microsecond=0)
    legs, skipped = [], []
    for p in held:
        sym = p.symbol
        parts = sym.split("-")
        if len(parts) == 4 and parts[0] in ("C", "P") and parts[1] in COINS:
            coin, kind, strike, expiry = parts[1], "call" if parts[0] == "C" else "put", Decimal(parts[2]), parse_expiry(sym)
            if expiry is None or expiry <= now:
                skipped.append(f"{sym}: expiry not readable or already passed")
                continue
        elif sym.endswith("USD") and sym[:-3] in COINS:
            coin, kind, strike, expiry = sym[:-3], "future", None, None
        else:
            skipped.append(f"{sym}: not a contract Q-Helios has prices for (BTC, ETH, XRP, SOL, XAUT)")
            continue
        legs.append(Position(symbol=sym, underlying=coin, contract_type=kind, side="long" if p.size > 0 else "short",
                             strike=strike, expiry=expiry, quantity_lots=Decimal(str(abs(p.size))),
                             entry_price=Decimal(str(p.entry_price)), opened_at=now, closed_at=None, source="published"))
    return legs, skipped


def crash_legs(legs: list, db: Session, account: str) -> list[AccountScenario]:
    from collections import Counter

    from app.engines.runner import MarketCache, RunSettings, load_scenarios, run_strategy

    coin = Counter(l.underlying for l in legs).most_common(1)[0][0]
    strategy = Strategy(name=f"My Delta {account} account", provider="(your account)", underlying=coin,
                        instrument_type="futures" if all(l.contract_type == "future" for l in legs) else "options")
    strategy.positions = legs
    settings = RunSettings(use_position_model=False, trades_to_test=1)
    outcomes = run_strategy(strategy, load_scenarios(db, None), settings, MarketCache(db, settings.interval))
    if strategy in db:
        db.expunge(strategy)
    return sorted((AccountScenario(scenario_name=o.scenario_name, has_enough_data=o.has_enough_data,
                                   pnl_usd=None if o.pnl_usd is None else round(o.pnl_usd, 2)) for o in outcomes),
                  key=lambda x: x.pnl_usd if x.pnl_usd is not None else float("inf"))


def crash_account(client: DeltaClient, held, legs: list, db: Session, account: str,
                  extra_legs: list | None = None) -> tuple[list[AccountScenario], list[str]]:
    from app.engines.runner import load_scenarios

    stops = stops_by_symbol(client.open_orders(), held)
    stopped = {p.symbol: p for p in held if p.symbol in stops}
    marks = {sym: client.mark_price(sym) for sym in stopped}
    rest = [l for l in legs if l.symbol not in stopped] + list(extra_legs or [])
    base = {x.scenario_name: x for x in crash_legs(rest, db, account)} if rest else {}
    lines = []
    for sc in load_scenarios(db, None):
        if rest:
            b = base.get(sc.name)
            if b is None or b.pnl_usd is None:
                lines.append(AccountScenario(scenario_name=sc.name, has_enough_data=False, pnl_usd=None))
                continue
            pnl = b.pnl_usd
        else:
            pnl = 0.0
        for sym, p in stopped.items():
            coin = sym.removesuffix("USD")
            pnl += futures_pnl(p.size, coin, marks[sym], float((sc.shocks or {}).get(coin, 0) or 0), stops[sym])
        lines.append(AccountScenario(scenario_name=sc.name, has_enough_data=True, pnl_usd=round(pnl, 2)))
    lines.sort(key=lambda x: x.pnl_usd if x.pnl_usd is not None else float("inf"))
    notes = [f"{sym}: stop at {stops[sym]:g} (today {marks[sym]:g}); a move past it is counted as closed there. "
             f"A very fast move can fill a stop at a worse price." for sym in stopped]
    return lines, notes


def account_risk(client: DeltaClient, db: Session, account: str) -> AccountRisk:
    try:
        held = client.open_positions()
    except RuntimeError as err:
        raise delta_error(err)
    legs, skipped = legs_from_delta(held)
    note = (f"Your positions open on Delta's {account} account right now, sizes as Delta reports them, measured on "
            "every stored scenario from today's prices. Read only: nothing is saved and nothing is sent. "
            "Facts, not advice.")
    if not legs:
        return AccountRisk(account=account, legs=[], skipped=skipped, worst=None, scenarios=[], note=note)
    try:
        lines, stop_notes = crash_account(client, held, legs, db, account)
    except RuntimeError as err:
        raise delta_error(err)
    worst = next((x for x in lines if x.pnl_usd is not None), None)
    return AccountRisk(account=account, skipped=skipped, worst=worst, scenarios=lines, note=note, stops=stop_notes,
                       legs=[AccountLeg(symbol=l.symbol, coin=l.underlying, kind=l.contract_type, side=l.side,
                                        lots=float(l.quantity_lots)) for l in legs])



def build_hedge(body: HedgeRequest, db: Session, client: DeltaClient, now=None) -> tuple[HedgePlan, list[dict]]:
    from datetime import datetime, timezone

    from app.integrations import delta_hedge
    from app.integrations.delta_orders import OpenPosition

    now = now or datetime.now(timezone.utc)
    limit = body.max_loss_usd

    def plan(decision, explanation, before=None, after=None, orders=(), blockers=(), token=None, cost=None):
        return HedgePlan(decision=decision, max_loss_usd=limit,
                         worst_before_usd=before.pnl_usd if before else None,
                         worst_before_scenario=before.scenario_name if before else None,
                         worst_after_usd=after.pnl_usd if after else None,
                         worst_after_scenario=after.scenario_name if after else None,
                         cost_usd=cost, orders=list(orders), can_send=bool(token) and not blockers,
                         blockers=list(blockers), confirm_token=token, explanation=explanation)

    try:
        held = client.open_positions()
        legs, _ = legs_from_delta(held)
        if not legs:
            return plan("no_positions", "No positions are open on your Delta demo account, so there is nothing to hedge."), []
        before_lines, stop_notes = crash_account(client, held, legs, db, "demo")
        before = next((x for x in before_lines if x.pnl_usd is not None), None)
        if before is None:
            return plan("no_option", "No number: the crash test has no result for these positions, and Q-Helios "
                                     "won't guess, so no hedge is prepared."), []
        if before.pnl_usd >= -limit:
            counted = f" Your open stop orders are counted ({'; '.join(stop_notes)})" if stop_notes else ""
            return plan("inside_limit", f"No hedge needed: the worst scenario ({before.scenario_name}) would cost "
                                        f"${-min(before.pnl_usd, 0):,.2f}, inside your ${limit:,.2f}.{counted} Nothing to send.",
                        before=before), []
        coins = [c for c in delta_hedge.net_futures_lots(held) if c in delta_hedge.OPTION_COINS]
        tickers = {c: client.option_tickers(c) for c in coins}
        spots = {c: client.mark_price(f"{c}USD") for c in coins}
    except RuntimeError as err:
        raise delta_error(err)

    choices = delta_hedge.choose(held, tickers, spots, body.protect_pct, now)
    rows = [HedgeOrderRead(coin=c.coin, position=f"{c.position_side} {c.lots} lot{'s' if c.lots != 1 else ''}",
                           symbol=c.ticker["symbol"] if c.ticker else None, lots=c.lots,
                           limit_price=delta_hedge.ask(c.ticker) if c.ticker else None,
                           cost_usd=round(delta_hedge.cost_usd(c), 2) if c.ticker else None, reason=c.reason)
            for c in choices]
    usable = [c for c in choices if c.ticker and c.lots > 0]
    if not usable:
        return plan("no_option", f"The worst scenario ({before.scenario_name}) would cost ${-before.pnl_usd:,.0f}, beyond "
                                 f"your ${limit:,.0f}, but no option on Delta fits to hedge it (see each line). A stop-loss "
                                 f"still can.", before=before, orders=rows), []
    extra = [OpenPosition(int(c.ticker["product_id"]), c.ticker["symbol"], float(c.lots), delta_hedge.ask(c.ticker))
             for c in usable]
    hedge_legs, _ = legs_from_delta(extra)
    try:
        after_lines, _ = crash_account(client, held, legs, db, "demo", extra_legs=hedge_legs)
    except RuntimeError as err:
        raise delta_error(err)
    after = next((x for x in after_lines if x.pnl_usd is not None), None)
    orders = [delta_hedge.order_for(c) for c in usable]
    cost = round(sum(delta_hedge.cost_usd(c) for c in usable), 2)
    snapshot = {"positions": sorted((p.symbol, f"{float(p.size):g}") for p in held),
                "orders": [(o["product_symbol"], f"{float(o['size']):g}") for o in orders],
                "limit": f"{float(limit):.2f}", "protect": f"{float(body.protect_pct):.2f}"}
    token = hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()[:32]
    text = (f"The worst scenario ({before.scenario_name}) would cost ${-before.pnl_usd:,.0f}, beyond your ${limit:,.0f}. "
            f"Buying {', '.join(f'{c.lots} {c.ticker['symbol']}' for c in usable)} "
            f"for about ${cost:,.2f} changes the worst scenario to ")
    if after is None or after.pnl_usd is None:
        text += "no number (the options couldn't be measured)."
    else:
        text += f"{after.scenario_name}: ${-min(after.pnl_usd, 0):,.0f} (the cost of the options included)."
        if after.pnl_usd < -limit:
            text += (f" That is still beyond your ${limit:,.0f}: a closer strike (lower protection %) or a smaller "
                     f"position would go further.")
    if stop_notes:
        text += f" Your open stop orders are counted: {' '.join(stop_notes)}"
    text += (" Options bought can lose at most what was paid for them. Facts from the crash test, not advice: "
             "nothing is sent until you confirm.")
    return plan("hedge", text, before=before, after=after, orders=rows, token=token, cost=cost), orders


@router.post("/hedge/preview", response_model=HedgePlan)
def hedge_preview(body: HedgeRequest, db: Session = Depends(get_db), client: DeltaClient = Depends(get_delta_client)):
    plan, _ = build_hedge(body, db, client)
    return plan


@router.post("/hedge/send", response_model=HedgeSent)
def hedge_send(body: HedgeSend, db: Session = Depends(get_db), client: DeltaClient = Depends(get_delta_client)):
    plan, orders = build_hedge(HedgeRequest(max_loss_usd=body.max_loss_usd, protect_pct=body.protect_pct), db, client)
    if plan.decision != "hedge":
        return HedgeSent(done=["Nothing sent: " + plan.explanation], plan=plan)
    if plan.confirm_token != body.confirm_token:
        raise HTTPException(status_code=409, detail="Delta changed since your preview (positions or the options "
                                                    "available), so nothing was sent. Preview again and check it.")
    done = []
    try:
        for o in orders:
            r = client.place(o).get("result") or {}
            filled = float(r.get("size") or 0) - float(r.get("unfilled_size") or 0)
            price = r.get("average_fill_price")
            if filled > 0:
                done.append(f"Bought {filled:g} of {o['size']} lot(s) of {o['product_symbol']}"
                            f"{f' at {float(price):g}' if price else ''} (order id {r.get('id')}).")
            else:
                done.append(f"{o['product_symbol']}: not filled at {o['limit_price']} (no seller at that price this "
                            f"second), so the order was cancelled and nothing was bought. Preview again for today's ask.")
    except RuntimeError as err:
        raise HTTPException(status_code=502, detail=f"Delta refused part way: {err}. Done before the error: "
                                                    f"{' '.join(done) or 'nothing'}. Check your positions in Delta.")
    actions_log.record("hedge", "demo", done, plan.explanation)
    return HedgeSent(done=done, plan=plan)



class _Memo:

    def __init__(self, client):
        self.client, self._orders, self._marks = client, None, {}

    def open_orders(self):
        if self._orders is None:
            self._orders = self.client.open_orders()
        return self._orders

    def mark_price(self, symbol):
        if symbol not in self._marks:
            self._marks[symbol] = self.client.mark_price(symbol)
        return self._marks[symbol]


def build_guard(body: GuardRequest, db: Session, client: DeltaClient) -> tuple[GuardPlan, dict | None]:
    from app.integrations.delta_orders import OpenPosition

    sym, limit = body.symbol.strip().upper(), body.max_loss_usd
    if not (sym.endswith("USD") and sym[:-3] in COINS):
        raise HTTPException(status_code=422, detail=f"{sym}: the order guard takes perpetual futures only "
                                                    f"({', '.join(c + 'USD' for c in sorted(COINS))}).")
    sign = 1 if body.side == "buy" else -1

    def plan(decision, text, mark=None, before=None, after=None, fit=None, token=None):
        return GuardPlan(decision=decision, symbol=sym, side=body.side, lots=body.lots, mark_price=mark,
                         max_loss_usd=limit, worst_before_usd=before.pnl_usd if before else None,
                         worst_before_scenario=before.scenario_name if before else None,
                         worst_after_usd=after.pnl_usd if after else None,
                         worst_after_scenario=after.scenario_name if after else None,
                         max_lots_that_fit=fit, can_send=bool(token), confirm_token=token, explanation=text)

    memo = _Memo(client)
    try:
        held = client.open_positions()
        mark = memo.mark_price(sym)
        pid = client.product_id(sym)
        legs, _ = legs_from_delta(held)

        def worst(n):
            extra, _ = legs_from_delta([OpenPosition(pid, sym, sign * n, mark)]) if n else ([], [])
            if not legs and not extra:
                return None
            lines, notes = crash_account(memo, held, legs, db, "demo", extra_legs=extra)
            return next((x for x in lines if x.pnl_usd is not None), None), notes

        before, stop_notes = worst(0) if legs else (None, [])
        after, _ = worst(body.lots)
    except RuntimeError as err:
        raise delta_error(err)
    if after is None:
        return plan("no_number", "No number: the crash test has no result for this order, and Q-Helios won't guess, "
                                 "so it isn't allowed.", mark), None
    order_words = f"{body.side} {body.lots} lot{'s' if body.lots != 1 else ''} of {sym} (about {mark:,.2f} now)"
    now_words = (f"Your account as it is: worst scenario {before.scenario_name}, ${-min(before.pnl_usd, 0):,.2f}. "
                 if before else "Your account has no open positions. ")
    counted = f" Open stop orders counted: {' '.join(stop_notes)}" if stop_notes else ""
    if after.pnl_usd >= -limit:
        snapshot = {"positions": sorted((p.symbol, f"{float(p.size):g}") for p in held),
                    "order": [sym, body.side, body.lots], "limit": f"{float(limit):.2f}"}
        token = hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()[:32]
        return plan("allowed", f"Allowed: {order_words}. {now_words}With it: worst scenario {after.scenario_name}, "
                               f"${-min(after.pnl_usd, 0):,.2f}, inside your ${limit:,.2f}.{counted} The new lots have "
                               f"no stop of their own. Nothing is sent until you confirm. Facts, not advice.",
                    mark, before, after, body.lots, token), None
    lo, hi = 0, body.lots - 1
    try:
        while lo < hi:
            mid = (lo + hi + 1) // 2
            w = worst(mid)
            if w is not None and w[0] is not None and w[0].pnl_usd >= -limit:
                lo = mid
            else:
                hi = mid - 1
    except RuntimeError as err:
        raise delta_error(err)
    fit_words = (f"At most {lo} lot{'s' if lo != 1 else ''} of this order would fit your limit." if lo else
                 ("None of this order fits: " + ("your account is already beyond your limit before it."
                                                 if before and before.pnl_usd < -limit else "even 1 lot passes it.")))
    return plan("blocked", f"Blocked: {order_words}. {now_words}With it: worst scenario {after.scenario_name}, "
                           f"${-after.pnl_usd:,.2f}, beyond your ${limit:,.2f}. {fit_words}{counted} Nothing was sent. "
                           f"Facts, not advice.", mark, before, after, lo), None


@router.post("/guard/preview", response_model=GuardPlan)
def guard_preview(body: GuardRequest, db: Session = Depends(get_db), client: DeltaClient = Depends(get_delta_client)):
    plan, _ = build_guard(body, db, client)
    return plan


@router.post("/guard/send", response_model=GuardSent)
def guard_send(body: GuardSend, db: Session = Depends(get_db), client: DeltaClient = Depends(get_delta_client)):
    plan, _ = build_guard(GuardRequest(symbol=body.symbol, side=body.side, lots=body.lots,
                                       max_loss_usd=body.max_loss_usd), db, client)
    if plan.decision != "allowed":
        return GuardSent(done=["Nothing sent: " + plan.explanation], plan=plan)
    if plan.confirm_token != body.confirm_token:
        raise HTTPException(status_code=409, detail="Your Delta positions changed since the check, so nothing was "
                                                    "sent. Check the order again.")
    order = {"product_id": client.product_id(plan.symbol), "product_symbol": plan.symbol, "size": plan.lots,
             "side": plan.side, "order_type": "market_order"}
    try:
        r = client.place(order).get("result") or {}
    except RuntimeError as err:
        raise delta_error(err)
    filled = float(r.get("size") or 0) - float(r.get("unfilled_size") or 0)
    price = r.get("average_fill_price")
    done = [f"{'Bought' if plan.side == 'buy' else 'Sold'} {filled:g} of {plan.lots} lot(s) of {plan.symbol}"
            f"{f' at {float(price):g}' if price else ''} (order id {r.get('id')})." if filled > 0 else
            f"{plan.symbol}: Delta took the order (id {r.get('id')}) but reports nothing filled yet. Check it in Delta."]
    actions_log.record("order", "demo", done, plan.explanation)
    return GuardSent(done=done, plan=plan)



def recent_ranges(db: Session, symbols: list[str], hours: int = 168) -> dict[str, list[tuple[float, float]]]:
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import select

    from app.database.models import MarketData

    if not symbols:
        return {}
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    rows = db.execute(select(MarketData.symbol, MarketData.low, MarketData.high, MarketData.close)
                      .where(MarketData.symbol.in_(symbols), MarketData.interval == "1h", MarketData.observed_at >= since)
                      .order_by(MarketData.observed_at)).all()
    out: dict[str, list[tuple[float, float]]] = {}
    for sym, lo, hi, close in rows:
        out.setdefault(sym, []).append((float(lo if lo is not None else close), float(hi if hi is not None else close)))
    return out


def stop_health_for(client: DeltaClient, db: Session, account: str) -> StopHealth:
    from app.integrations.delta_orders import stop_health

    try:
        held, orders = client.open_positions(), client.open_orders()
        syms = sorted({p.symbol for p in held if p.symbol.endswith("USD") and "-" not in p.symbol} |
                      {o.get("product_symbol") for o in orders if (o.get("product_symbol") or "").endswith("USD")
                       and "-" not in (o.get("product_symbol") or "")})
        marks = {s: client.mark_price(s) for s in syms}
    except RuntimeError as err:
        raise delta_error(err)
    lines = stop_health(held, orders, marks, recent_ranges(db, syms))
    return StopHealth(lines=[StopHealthLine(**l) for l in lines], note=(
        f"Your futures positions and reduce-only stop orders on Delta's {account} account right now, with stored hourly "
        "prices of the last 7 days. Read only: nothing is changed on Delta. A very fast move can jump past a stop. "
        "Facts, not advice."))


@router.get("/stop-health", response_model=StopHealth)
def demo_stop_health(db: Session = Depends(get_db), client: DeltaClient = Depends(get_delta_client)):
    return stop_health_for(client, db, "demo")


@router.get("/account-risk", response_model=AccountRisk)
def demo_account_risk(db: Session = Depends(get_db), client: DeltaClient = Depends(get_delta_client)):
    return account_risk(client, db, "demo")



def live_reasons() -> list[str]:
    from app.core import auth

    reasons = []
    if os.getenv("QH_LIVE_STOPS", "").strip() != "1":
        reasons.append("QH_LIVE_STOPS=1 is not set in .env.local (real-account stops are switched off).")
    if not auth.enabled():
        reasons.append("Access keys are off: switch them on first (python -m app.core.auth new delta), so only a "
                       "Delta key can reach a real account.")
    if not (os.getenv("DELTA_LIVE_API_KEY") and os.getenv("DELTA_LIVE_API_SECRET")):
        reasons.append("No DELTA_LIVE_API_KEY / DELTA_LIVE_API_SECRET in .env.local (separate from the demo keys).")
    return reasons


def get_live_client() -> DeltaClient:
    reasons = live_reasons()
    if reasons:
        raise HTTPException(status_code=403, detail="Real-account stops are locked: " + " ".join(reasons))
    return DeltaClient(os.environ["DELTA_LIVE_API_KEY"], os.environ["DELTA_LIVE_API_SECRET"], LIVE_URL)


@router.get("/live/status", response_model=LiveStatus)
def live_status():
    reasons = live_reasons()
    return LiveStatus(allowed=not reasons, reasons=reasons, note=(
        "Real-account stops are unlocked: every send still needs a fresh preview and the typed phrase "
        f"'{LIVE_PHRASE}'." if not reasons else "Real-account stops are locked (the safe default)."))


@router.get("/live/positions", response_model=list[DeltaPositionRead])
def live_positions(client: DeltaClient = Depends(get_live_client)):
    return delta_positions(client)


@router.get("/live/account-risk", response_model=AccountRisk)
def live_account_risk(db: Session = Depends(get_db), client: DeltaClient = Depends(get_live_client)):
    return account_risk(client, db, "live")


@router.post("/live/stop-loss/preview", response_model=StopLossPlan)
def live_stop_loss_preview(body: StopLossRequest, db: Session = Depends(get_db),
                           client: DeltaClient = Depends(get_live_client)):
    plan, _ = build_plan(body, db, client, account="live")
    return plan


@router.post("/live/stop-loss/send", response_model=StopLossSent)
def live_stop_loss_send(body: LiveStopLossSend, db: Session = Depends(get_db),
                        client: DeltaClient = Depends(get_live_client)):
    if body.typed_confirmation != LIVE_PHRASE:
        raise HTTPException(status_code=422, detail=f"Not sent: type exactly '{LIVE_PHRASE}' to place real orders.")
    request = StopLossRequest(subscriber_id=body.subscriber_id, strategy_id=body.strategy_id, symbols=body.symbols)
    plan, todo = build_plan(request, db, client, account="live")
    if plan.blockers:
        raise HTTPException(status_code=422, detail="Not sent: " + " ".join(plan.blockers))
    if plan.nothing_to_send:
        return StopLossSent(done=["Everything is already in place: nothing sent."], plan=plan)
    if plan.confirm_token != body.confirm_token:
        raise HTTPException(status_code=409, detail="Delta changed since your preview (price, positions or orders), "
                                                    "so nothing was sent. Preview again and check the new orders.")
    try:
        done = _place(todo, client)
    except PartialSend as err:
        actions_log.record("stop", plan.account, err.done, plan.rule_message + " (Delta refused part way)")
        raise
    actions_log.record("stop", plan.account, done, plan.rule_message)
    return StopLossSent(done=done, plan=plan)
