import math

from app.integrations.delta_orders import CONTRACT_SIZES, OpenPosition

STYLES = {
    "none": "off",
    "aggressive": "aggressive: the highest price of the last 48 hours (lets a winner run)",
    "short_term": "short-term: one average hourly range above entry (a quick exit)",
    "balanced": "balanced: half the lots at a 1:1 target (as far above entry as the stop is below)",
    "loss_cover": "loss covering: entry + 0.2% (fees covered), only while the trade is below that",
}
AGGRESSIVE_HOURS = 48
RANGE_HOURS = 14
FEES_PCT = 0.2
KEEP_WITHIN_PCT = 0.5


def avg_range(chart: list[tuple[float, float]]) -> float:
    recent = chart[-RANGE_HOURS:]
    return sum(hi - lo for lo, hi in recent) / len(recent)


def target_for(style: str, p: OpenPosition, mark: float, chart: list[tuple[float, float]],
               stop: float | None) -> tuple[float | None, int, str]:
    long = p.size > 0
    lots = int(abs(p.size))
    sign = 1 if long else -1
    if len(chart) < 3:
        return None, lots, "not enough of its hourly chart to set a target"
    rng = avg_range(chart)
    if style == "aggressive":
        window = chart[-AGGRESSIVE_HOURS:]
        swing = max(hi for _, hi in window) if long else min(lo for lo, _ in window)
        beyond = (swing > mark) if long else (swing < mark)
        if beyond:
            return swing, lots, f"the {'highest' if long else 'lowest'} price of the last {AGGRESSIVE_HOURS} hours"
        return mark + sign * 2 * rng, lots, (f"already past the {AGGRESSIVE_HOURS}-hour {'high' if long else 'low'}, "
                                             f"so 2 average hourly ranges ({2 * rng:,.1f}) from today's price")
    if style == "short_term":
        target = p.entry_price + sign * rng
        floor = mark + sign * 0.25 * rng
        if (target < floor) if long else (target > floor):
            return floor, lots, f"entry + 1 hourly range had passed, so 0.25 range ({0.25 * rng:,.1f}) from today's price"
        return target, lots, f"entry + 1 average hourly range ({rng:,.1f})"
    if style == "balanced":
        if stop is None:
            return None, lots, "no stop yet to measure the risk from (the stop rule places one first)"
        risk = (p.entry_price - stop) if long else (stop - p.entry_price)
        if risk <= 0:
            return None, lots, "the stop is already at or past the entry (profit locked): no 1:1 target needed"
        half = max(1, math.floor(lots / 2))
        return p.entry_price + sign * risk, half, f"1:1, {risk:,.1f} from entry, the same distance as the stop"
    if style == "loss_cover":
        target = p.entry_price * (1 + sign * FEES_PCT / 100)
        above = (mark >= target) if long else (mark <= target)
        if above:
            return None, lots, "already above break-even plus fees: nothing to cover (the stop protects the gain)"
        return target, lots, f"entry + {FEES_PCT:g}% (fees covered)"
    return None, lots, "take-profit is off"


def tp_line(style: str, p: OpenPosition, open_orders: list[dict], mark: float | None,
            chart: list[tuple[float, float]] | None, stop: float | None) -> dict | None:
    if style == "none":
        return None
    sym, long = p.symbol, p.size > 0
    side = "sell" if long else "buy"
    same = [o for o in open_orders if o.get("stop_order_type") == "take_profit_order" and o.get("reduce_only")
            and o.get("product_symbol") == sym and o.get("side") == side and o.get("state") in ("open", "pending")]
    base = {"symbol": sym, "kind": "take_profit", "source": "take-profit rule"}
    if mark is None:
        return {**base, "action": "blocked", "plan": None, "text": f"{sym}: no current price: no take-profit this cycle."}
    target, lots, why = target_for(style, p, mark, chart or [], stop)
    if target is None:
        return {**base, "action": "skipped", "plan": None, "text": f"{sym} take-profit ({STYLES[style]}): {why}."}
    if (target <= mark) if long else (target >= mark):
        return {**base, "action": "blocked", "plan": None,
                "text": f"{sym} take-profit at {target:,.1f}: not sent, today's price {mark:,.1f} is already past it."}
    units = lots * CONTRACT_SIZES[p.asset]
    gain = (target - p.entry_price) * units * (1 if long else -1)
    words = (f"{side.capitalize()} {lots} {sym} when the price reaches {target:,.1f} ({style.replace('_', '-')} "
             f"style: {why}): "
             f"about ${gain:,.2f} {'gained' if gain >= 0 else 'lost'} vs entry on those lots")
    close = [o for o in same if int(o.get("unfilled_size") or o.get("size") or 0) == lots
             and abs(float(o.get("stop_price") or 0) - target) / target * 100 <= KEEP_WITHIN_PCT]
    if len(same) == 1 and close:
        held_at = float(close[0]["stop_price"])
        return {**base, "action": "keep", "plan": None,
                "text": f"Take-profit on {sym} at {held_at:,.1f} for {lots} lot(s) is already on Delta (within "
                        f"{KEEP_WITHIN_PCT:g}% of this cycle's {target:,.1f}): nothing to do."}
    order = {"product_id": p.product_id, "product_symbol": sym, "size": lots, "side": side,
             "order_type": "market_order", "stop_order_type": "take_profit_order", "stop_price": f"{target:.8g}",
             "stop_trigger_method": "mark_price", "reduce_only": True}
    plan = {"action": "replace" if same else "place", "order": order, "old": same}
    text = (f"{words}: will cancel {len(same)} older take-profit(s) and place this." if same else
            f"{words}: none yet, will place it.") + f" {abs(target - mark) / mark * 100:.2f}% from today's price."
    return {**base, "action": plan["action"], "plan": plan, "text": text}
