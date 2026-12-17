import json
import threading
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

from app.integrations.delta_orders import (
    CONTRACT_SIZES, OpenPosition, plan_changes, stop_distance, stop_orders,
)
from app.core.paths import STATE_DIR

SETTINGS_FILE = STATE_DIR / "autopilot.json"
MAX_ACTIONS_PER_HOUR = 20
SWING_BUFFER = 0.5
ATR_HOURS = 14
MAX_ERRORS = 3
DEFAULTS = {"enabled": False, "default_kind": "max_loss_usd", "default_value": 5.0, "trail_on_delta": False, "tp_style": "none", "links": [],
            "switched_off_reason": None, "changed_at": None}

_lock = threading.Lock()
CYCLE_LOCK = threading.Lock()
_actions: deque = deque()
STATUS: dict = {"last_run": None, "last_result": None, "errors_in_a_row": 0, "last_error": None}


class CycleBusy(Exception):
    pass


def load() -> dict:
    try:
        data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    return {**DEFAULTS, **data}


def save(settings: dict) -> dict:
    data = {k: settings.get(k, v) for k, v in DEFAULTS.items()}
    data["changed_at"] = datetime.now(timezone.utc).isoformat()
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = SETTINGS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    tmp.replace(SETTINGS_FILE)
    return data


def swing_stop(long: bool, chart: list[tuple[float, float]], hours: int) -> float:
    if len(chart) < max(3, min(hours, ATR_HOURS) // 2):
        raise ValueError("not enough of its hourly chart to read a swing low/high (Delta sent too few candles)")
    window = chart[-hours:]
    recent = chart[-ATR_HOURS:]
    buffer = SWING_BUFFER * sum(hi - lo for lo, hi in recent) / len(recent)
    return min(lo for lo, _ in window) - buffer if long else max(hi for _, hi in window) + buffer


def default_stop(p: OpenPosition, kind: str, value: float, chart: list[tuple[float, float]] | None = None) -> dict:
    long = p.size > 0
    units = abs(p.size) * CONTRACT_SIZES[p.asset]
    if kind == "max_loss_usd":
        stop = p.entry_price - value / units if long else p.entry_price + value / units
    elif kind == "pct_from_entry":
        gap = p.entry_price * value / 100
        stop = p.entry_price - gap if long else p.entry_price + gap
    else:
        try:
            stop = swing_stop(long, chart or [], int(value))
        except ValueError as err:
            raise ValueError(f"{p.symbol}: {err}") from None
    share = max((p.entry_price - stop) if long else (stop - p.entry_price), 0.0) * units
    if stop <= 0:
        raise ValueError(f"{p.symbol}: the default rule puts the stop at or below zero.")
    liq = p.liquidation_price
    return {"product_id": p.product_id, "product_symbol": p.symbol, "size": int(abs(p.size)),
            "side": "sell" if long else "buy", "order_type": "market_order", "stop_order_type": "stop_loss_order",
            "stop_price": f"{stop:.8g}", "stop_trigger_method": "mark_price", "reduce_only": True,
            "_allowed_loss_usd": round(share, 2), "_liquidation_price": liq,
            "_beyond_liquidation": bool(liq) and (stop <= liq if long else stop >= liq)}


def rule_words(kind: str, value: float) -> str:
    if kind == "max_loss_usd":
        return f"default rule: at most ${value:g} loss per position"
    if kind == "pct_from_entry":
        return f"default rule: stop {value:g}% from the entry price"
    return (f"chart rule: past the swing low/high of the last {value:g} hours, by half the average hourly range")


def never_looser(plan: dict, mark: float | None) -> dict:
    if plan["action"] != "replace" or mark is None:
        return plan
    o = plan["order"]
    olds = [float(x.get("stop_price") or 0) for x in plan["old"]]
    if o["side"] == "sell":
        ok = [x for x in olds if 0 < x < mark]
        tight = max(ok, default=None)
        if tight is not None and tight > float(o["stop_price"]):
            o = {**o, "stop_price": f"{tight:.8g}", "_kept_tighter": True}
    else:
        ok = [x for x in olds if x > mark]
        tight = min(ok, default=None)
        if tight is not None and tight < float(o["stop_price"]):
            o = {**o, "stop_price": f"{tight:.8g}", "_kept_tighter": True}
    return {**plan, "order": o}


def plan_cycle(held: list[OpenPosition], open_orders: list[dict], marks: dict[str, float], settings: dict,
               fired: dict[str, tuple[float, float, str]],
               charts: dict[str, list[tuple[float, float]]] | None = None) -> list[dict]:
    futures = [p for p in held if p.symbol.endswith("USD") and "-" not in p.symbol and p.asset in CONTRACT_SIZES]
    lines, by_rule = [], {}
    for p in futures:
        if p.symbol in fired:
            by_rule.setdefault(fired[p.symbol], []).append(p)
    orders: list[tuple[dict, str]] = []
    for (amount, slider, message), ps in by_rule.items():
        try:
            for o in stop_orders(ps, amount, slider):
                orders.append((o, f"your fired rule ({slider:g}% stop on ${amount:,.0f}): {message}"))
        except ValueError as err:
            for p in ps:
                lines.append({"symbol": p.symbol, "source": "fired rule", "action": "blocked", "plan": None,
                              "text": f"{p.symbol}: can't build the stop from your fired rule: {err}"})
    for p in futures:
        if p.symbol in fired:
            continue
        try:
            orders.append((default_stop(p, settings["default_kind"], float(settings["default_value"]),
                                        (charts or {}).get(p.symbol)),
                           rule_words(settings["default_kind"], float(settings["default_value"]))))
        except ValueError as err:
            lines.append({"symbol": p.symbol, "source": "default rule", "action": "blocked", "plan": None,
                          "text": f"{err}: no stop sent this cycle."})
    trail = settings.get("trail_on_delta") and settings.get("default_kind") == "swing_low"
    for o, why in orders:
        sym = o["product_symbol"]
        if trail and not why.startswith("your fired rule"):
            lines.append(trailing_line(o, why, open_orders, marks.get(sym)))
            continue
        [plan] = plan_changes([o], open_orders, marks)
        plan = never_looser(plan, marks.get(sym))
        o = plan["order"]
        where, gap = stop_distance(o, marks[sym]) if marks.get(sym) else (None, None)
        source = "fired rule" if why.startswith("your fired rule") else "default rule"
        words = f"{o['side'].capitalize()} {o['size']} {sym} at {o['stop_price']} ({why})"
        if plan["action"] != "keep" and o["_beyond_liquidation"]:
            lines.append({"symbol": sym, "source": source, "action": "blocked", "plan": None, "text":
                          f"{words}: not sent, Delta liquidates at {o['_liquidation_price']:g} before this stop "
                          f"(it would never fire). Add margin or use a tighter rule."})
        elif plan["action"] != "keep" and where == "passed":
            lines.append({"symbol": sym, "source": source, "action": "blocked", "plan": None, "text":
                          f"{words}: not sent, the price ({marks[sym]:g}) is already past it, so it would close the "
                          f"position at once. Close it yourself in Delta if you want out."})
        else:
            extra = " (kept your tighter price)" if o.get("_kept_tighter") else ""
            held_at = float(plan["old"][0].get("stop_price") or 0) if plan["action"] == "keep" and plan["old"] else None
            kept = (f"Your stop on {sym} at {held_at:g} is already on Delta and at least as tight as the rule's "
                    f"{o['stop_price']} ({why}): kept, nothing to do." if held_at and abs(held_at - float(o["stop_price"])) > 1e-9
                    else f"{words}: already on Delta, nothing to do.")
            text = {"keep": kept,
                    "place": f"{words}: no stop yet, will place it{extra}.",
                    "replace": f"{words}: will cancel {len(plan['old'])} older stop(s) and place this{extra}."}[plan["action"]]
            if gap is not None and plan["action"] != "keep":
                text += f" {gap:.2f}% from today's price."
            lines.append({"symbol": sym, "source": source, "action": plan["action"],
                          "plan": plan if plan["action"] != "keep" else None, "text": text})
    style = settings.get("tp_style") or "none"
    if style != "none":
        from app.integrations.take_profit import tp_line
        for p in futures:
            planned = next((l for l in lines if l["symbol"] == p.symbol and l.get("plan")), None)
            line = tp_line(style, p, open_orders, marks.get(p.symbol), (charts or {}).get(p.symbol),
                           current_stop(p, open_orders, planned))
            if line:
                lines.append(line)
    lines += leftover_lines(held, open_orders)
    return sorted(lines, key=lambda x: (x["symbol"], x.get("kind") == "take_profit"))


LEFTOVER_TYPES = ("stop_loss_order", "take_profit_order")


def leftover_lines(held: list[OpenPosition], open_orders: list[dict]) -> list[dict]:
    open_syms = {p.symbol for p in held if p.size}
    by_sym: dict[str, list[dict]] = {}
    for o in open_orders:
        sym = str(o.get("product_symbol") or "")
        if (o.get("reduce_only") and o.get("stop_order_type") in LEFTOVER_TYPES and sym.endswith("USD") and "-" not in sym
                and sym not in open_syms and o.get("state", "pending") in ("open", "pending")):
            by_sym.setdefault(sym, []).append(o)
    lines = []
    for sym, orders in sorted(by_sym.items()):
        what = ", ".join(f"{'take-profit' if o['stop_order_type'] == 'take_profit_order' else 'stop'} {o.get('id')}"
                         for o in orders)
        lines.append({"symbol": sym, "source": "cleanup", "action": "cancel", "plan": None, "cancel": orders,
                      "text": f"No open {sym} position, so the leftover {what} will be cancelled: they can't protect "
                              f"anything now and would wrongly apply to your next {sym} position."})
    return lines


def current_stop(p: OpenPosition, open_orders: list[dict], planned: dict | None) -> float | None:
    long = p.size > 0
    held = [float(o["stop_price"]) for o in open_orders if o.get("stop_order_type") == "stop_loss_order"
            and o.get("reduce_only") and o.get("product_symbol") == p.symbol and o.get("stop_price")
            and o.get("side") == ("sell" if long else "buy") and o.get("state") in ("open", "pending")]
    if held:
        return max(held) if long else min(held)
    if planned:
        o = planned["plan"]["order"]
        if o.get("stop_price"):
            return float(o["stop_price"])
        return o.get("_starts_at")
    return None


def trailing_line(o: dict, why: str, open_orders: list[dict], mark: float | None) -> dict:
    sym, sell = o["product_symbol"], o["side"] == "sell"
    same = [x for x in open_orders if x.get("stop_order_type") == "stop_loss_order" and x.get("reduce_only")
            and x.get("product_id") == o["product_id"] and x.get("side") == o["side"]
            and x.get("state") in ("open", "pending")]
    covered = [x for x in same if x.get("trail_amount") and int(x.get("unfilled_size") or x.get("size") or 0) == o["size"]]
    if len(same) == 1 and covered:
        now_at = covered[0].get("stop_price")
        return {"symbol": sym, "source": "default rule", "action": "keep", "plan": None, "text":
                f"Delta's own trailing stop on {sym} ({abs(float(covered[0]['trail_amount'])):g} behind the best price"
                f"{f', now at {float(now_at):g}' if now_at else ''}) covers all {o['size']} lot(s): Delta moves it, "
                f"nothing to do."}
    if mark is None:
        return {"symbol": sym, "source": "default rule", "action": "blocked", "plan": None,
                "text": f"{sym}: no current price, so the trailing distance can't be set: nothing sent."}
    start = float(o["stop_price"])
    olds = [float(x.get("stop_price") or 0) for x in same if x.get("stop_price")]
    tight = [x for x in olds if (start < x < mark if sell else mark < x < start)]
    kept = bool(tight)
    if tight:
        start = max(tight) if sell else min(tight)
    distance = (mark - start) if sell else (start - mark)
    words = f"{o['side'].capitalize()} {o['size']} {sym}: Delta's trailing stop, {distance:,.1f} behind the price " \
            f"(starts at {start:,.1f}; {why})"
    liq = o["_liquidation_price"]
    if distance <= 0:
        return {"symbol": sym, "source": "default rule", "action": "blocked", "plan": None,
                "text": f"{words}: not sent, the price ({mark:g}) is already past it."}
    if liq and (start <= liq if sell else start >= liq):
        return {"symbol": sym, "source": "default rule", "action": "blocked", "plan": None,
                "text": f"{words}: not sent, Delta liquidates at {liq:g} before it would fire."}
    order = {k: v for k, v in o.items() if k != "stop_price"}
    order["trail_amount"] = f"{(-distance if sell else distance):.8g}"
    order["_starts_at"] = round(start, 2)
    plan = {"action": "replace" if same else "place", "order": order, "old": same}
    extra = " (from your tighter stop)" if kept else ""
    text = (f"{words}: will cancel {len(same)} older stop(s) and place it{extra}." if same else
            f"{words}: no stop yet, will place it{extra}.") + f" {distance / mark * 100:.2f}% from today's price."
    return {"symbol": sym, "source": "default rule", "action": plan["action"], "plan": plan, "text": text}


def actions_left(now: float | None = None) -> int:
    now = now or time.time()
    with _lock:
        while _actions and now - _actions[0] > 3600:
            _actions.popleft()
        return MAX_ACTIONS_PER_HOUR - len(_actions)


def count_action(n: int = 1) -> None:
    with _lock:
        _actions.extend([time.time()] * n)
