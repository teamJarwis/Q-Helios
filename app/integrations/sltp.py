import hashlib
import json

from app.integrations.delta_orders import CONTRACT_SIZES, OpenPosition

KINDS = {"stop": "stop_loss_order", "take_profit": "take_profit_order"}
NEAR_PCT = 0.3


def _existing(open_orders: list[dict], sym: str, side: str, kind: str) -> list[dict]:
    return [o for o in open_orders if o.get("stop_order_type") == KINDS[kind] and o.get("reduce_only")
            and o.get("product_symbol") == sym and o.get("side") == side and o.get("state", "pending") in ("open", "pending")]


def plan(p: OpenPosition, open_orders: list[dict], mark: float | None, stop_price: float | None,
         tp_price: float | None, tp_lots: int | None, trail: bool = False) -> dict:
    long, lots = p.size > 0, int(abs(p.size))
    side = "sell" if long else "buy"
    units_per_lot = CONTRACT_SIZES[p.asset]
    lines, todo, blockers, notes = [], [], [], []
    if stop_price is None and tp_price is None:
        blockers.append("Enter a stop-loss price, a take-profit price, or both.")
    if mark is None:
        blockers.append(f"No current price for {p.symbol}, so nothing can be checked. Try again.")

    def add(kind: str, price: float, size: int) -> None:
        old = _existing(open_orders, p.symbol, side, kind)
        order = {"product_id": p.product_id, "product_symbol": p.symbol, "size": size, "side": side,
                 "order_type": "market_order", "stop_order_type": KINDS[kind], "stop_price": f"{price:.8g}",
                 "stop_trigger_method": "mark_price", "reduce_only": True}
        if kind == "stop" and trail:
            gap = abs(mark - price)
            del order["stop_price"]
            order["trail_amount"] = f"{(-gap if side == 'sell' else gap):.8g}"
            notes.append(f"Trailing stop: Delta keeps it {gap:,.4g} behind the best price and moves it with the market, "
                         f"24/7, with no computer on.")
        usd = round((price - p.entry_price) * (1 if long else -1) * size * units_per_lot, 2)
        gap = abs(price - mark) / mark * 100 if mark else None
        lines.append({"kind": kind, "side": side, "lots": size, "price": price, "usd_if_filled": usd,
                      "gap_pct": round(gap, 2) if gap is not None else None, "action": "replace" if old else "place",
                      "cancels": [str(o.get("id")) for o in old]})
        todo.append({"action": "replace" if old else "place", "order": order, "old": old})

    if stop_price is not None and mark is not None:
        liq = p.liquidation_price
        if stop_price <= 0:
            blockers.append("The stop-loss price must be above zero.")
        elif (long and stop_price >= mark) or (not long and stop_price <= mark):
            blockers.append(f"The stop-loss {stop_price:,.4g} is already past today's price {mark:,.4g}: it would close the "
                            f"position at once. Put it {'below' if long else 'above'} the price, or close the position yourself.")
        elif liq and ((long and stop_price <= liq) or (not long and stop_price >= liq)):
            blockers.append(f"Delta would liquidate at {liq:,.4g} before a stop at {stop_price:,.4g} could fire. Use a stop "
                            f"{'above' if long else 'below'} {liq:,.4g}.")
        else:
            if abs(stop_price - mark) / mark * 100 < NEAR_PCT:
                notes.append(f"The stop is less than {NEAR_PCT:g}% from today's price: a small move will trigger it.")
            add("stop", stop_price, lots)
    if tp_price is not None and mark is not None:
        size = lots if tp_lots is None else tp_lots
        if tp_price <= 0:
            blockers.append("The take-profit price must be above zero.")
        elif not 1 <= size <= lots:
            blockers.append(f"Take-profit lots must be between 1 and {lots}.")
        elif (long and tp_price <= mark) or (not long and tp_price >= mark):
            blockers.append(f"The take-profit {tp_price:,.4g} is already past today's price {mark:,.4g}: it would close at once. "
                            f"Put it {'above' if long else 'below'} the price.")
        else:
            add("take_profit", tp_price, size)
    seed = json.dumps([p.symbol, p.size, p.entry_price,
                       [[t["order"]["stop_order_type"], t["order"]["size"], t["order"].get("stop_price") or t["order"].get("trail_amount"),
                         sorted(str(o.get("id")) for o in t["old"])] for t in todo]], sort_keys=True)
    can_send = bool(todo) and not blockers
    return {"symbol": p.symbol, "side": "long" if long else "short", "lots": lots, "entry_price": p.entry_price,
            "mark_price": mark, "lines": lines, "blockers": blockers, "notes": notes, "can_send": can_send,
            "confirm_token": hashlib.sha256(("sltp|" + seed).encode()).hexdigest()[:24] if can_send else None,
            "todo": todo}
