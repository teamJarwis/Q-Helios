import hashlib
import hmac
import json
import time
from dataclasses import dataclass

from app.engines.crash_test import CONTRACT_SIZES

LIVE_URL = "https://api.india.delta.exchange"
TESTNET_URL = "https://cdn-ind.testnet.deltaex.org"


@dataclass
class OpenPosition:
    product_id: int
    symbol: str
    size: float
    entry_price: float
    liquidation_price: float | None = None

    @property
    def asset(self) -> str:
        parts = self.symbol.split("-")
        return parts[1] if len(parts) >= 4 else self.symbol.removesuffix("USD")

    @property
    def units(self) -> float:
        return abs(self.size) * CONTRACT_SIZES[self.asset]

    @property
    def notional(self) -> float:
        return self.units * self.entry_price


def stop_orders(positions: list[OpenPosition], amount_usd: float, slider_pct: float) -> list[dict]:
    if not 5 <= slider_pct <= 95:
        raise ValueError("Delta's stop-loss slider goes from 5% to 95%.")
    if amount_usd <= 0 or not positions:
        raise ValueError("Need a subscribed amount and at least one open position.")
    for p in positions:
        if p.asset not in CONTRACT_SIZES:
            raise ValueError(f"Unknown lot size for {p.symbol}.")
        if p.size == 0 or p.entry_price <= 0:
            raise ValueError(f"{p.symbol}: no open size or entry price.")
    allowed = amount_usd * slider_pct / 100.0
    total = sum(p.notional for p in positions)
    orders = []
    for p in positions:
        share = allowed * p.notional / total
        long = p.size > 0
        stop = p.entry_price - share / p.units if long else p.entry_price + share / p.units
        if stop <= 0:
            raise ValueError(f"{p.symbol}: the stop would be at or below zero; a smaller slider "
                             f"or a bigger position is needed for a stop here.")
        liq = p.liquidation_price
        beyond = bool(liq) and (stop <= liq if long else stop >= liq)
        orders.append({
            "product_id": p.product_id, "product_symbol": p.symbol,
            "size": int(abs(p.size)), "side": "sell" if long else "buy",
            "order_type": "market_order", "stop_order_type": "stop_loss_order",
            "stop_price": f"{stop:.8g}", "stop_trigger_method": "mark_price", "reduce_only": True,
            "_allowed_loss_usd": round(share, 2),
            "_liquidation_price": liq, "_beyond_liquidation": beyond,
        })
    return orders


NEAR_PCT = 1.0


def stop_distance(order: dict, mark_price: float, near_pct: float = NEAR_PCT) -> tuple[str, float]:
    if mark_price <= 0:
        raise ValueError("Need a current price above zero.")
    stop = float(order["stop_price"])
    d = (mark_price - stop) if order["side"] == "sell" else (stop - mark_price)
    d = d / mark_price * 100.0
    return ("passed" if d <= 0 else "near" if d < near_pct else "ok"), round(d, 2)


def at_least_as_protective(old: dict, new: dict, mark_price: float | None) -> bool:
    if mark_price is None or int(old.get("unfilled_size") or old.get("size") or 0) != new["size"]:
        return False
    was, wanted = float(old.get("stop_price") or 0), float(new["stop_price"])
    if new["side"] == "sell":
        return wanted <= was < mark_price
    return mark_price < was <= wanted


def plan_changes(new_orders: list[dict], open_orders: list[dict],
                 marks: dict[str, float] | None = None) -> list[dict]:
    plans = []
    for order in new_orders:
        same = [o for o in open_orders
                if o.get("stop_order_type") == "stop_loss_order" and o.get("reduce_only")
                and o.get("product_id") == order["product_id"] and o.get("side") == order["side"]
                and o.get("state") in ("open", "pending")]
        exact = [o for o in same if abs(float(o.get("stop_price") or 0) - float(order["stop_price"])) < 1e-9
                 and int(o.get("unfilled_size") or o.get("size") or 0) == order["size"]]
        mark = (marks or {}).get(order["product_symbol"])
        safer = [o for o in same if at_least_as_protective(o, order, mark)]
        if (exact or safer) and len(same) == 1:
            plans.append({"action": "keep", "order": order, "old": same})
        elif same:
            plans.append({"action": "replace", "order": order, "old": same})
        else:
            plans.append({"action": "place", "order": order, "old": []})
    return plans


def signature(secret: str, method: str, timestamp: str, path: str, query: str = "", body: str = "") -> str:
    return hmac.new(secret.encode(), (method + timestamp + path + query + body).encode(), hashlib.sha256).hexdigest()


class DeltaClient:

    def __init__(self, key: str, secret: str, base_url: str):
        import httpx

        self.key, self.secret = key, secret
        self.http = httpx.Client(base_url=base_url, timeout=30)

    def _request(self, method: str, path: str, params: dict | None = None, payload: dict | None = None) -> dict:
        query = "" if not params else "?" + "&".join(f"{k}={v}" for k, v in params.items())
        body = json.dumps(payload, separators=(",", ":")) if payload is not None else ""
        timestamp = str(int(time.time()))
        headers = {"api-key": self.key, "timestamp": timestamp, "User-Agent": "q-helios-stop-loss",
                   "signature": signature(self.secret, method, timestamp, path, query, body),
                   "Content-Type": "application/json"}
        try:
            response = self.http.request(method, path + query, content=body or None, headers=headers)
        except Exception as err:
            raise RuntimeError(f"Delta couldn't be reached for {method} {path} ({type(err).__name__})") from err
        try:
            data = response.json()
        except ValueError:
            raise RuntimeError(f"Delta answered {method} {path} with HTTP {response.status_code} and no data "
                               f"(busy or down for a moment); try again shortly") from None
        if response.status_code != 200 or not data.get("success"):
            raise RuntimeError(f"Delta refused {method} {path}: {data.get('error') or response.status_code}")
        return data

    def open_positions(self) -> list[OpenPosition]:
        result = self._request("GET", "/v2/positions/margined")["result"]
        return [OpenPosition(int(p["product_id"]), p["product_symbol"], float(p["size"]), float(p["entry_price"]),
                             float(p["liquidation_price"]) if p.get("liquidation_price") else None)
                for p in result if float(p.get("size") or 0) != 0]

    def mark_price(self, symbol: str) -> float:
        return float(self._request("GET", f"/v2/tickers/{symbol}")["result"]["mark_price"])

    def candles(self, symbol: str, hours: int) -> list[tuple[float, float]]:
        end = int(time.time())
        try:
            r = self.http.get("/v2/history/candles", params={"resolution": "1h", "symbol": symbol,
                                                             "start": end - hours * 3600, "end": end})
            rows = r.json().get("result") or []
        except Exception as err:
            raise RuntimeError(f"Delta couldn't be reached for {symbol}'s chart ({type(err).__name__})") from err
        return [(float(c["low"]), float(c["high"])) for c in sorted(rows, key=lambda c: c["time"])]

    def product_id(self, symbol: str) -> int:
        return int(self._request("GET", f"/v2/tickers/{symbol}")["result"]["product_id"])

    def open_orders(self) -> list[dict]:
        return self._request("GET", "/v2/orders")["result"]

    def cancel(self, order: dict) -> dict:
        return self._request("DELETE", "/v2/orders", payload={"id": order["id"], "product_id": order["product_id"]})

    def place(self, order: dict) -> dict:
        return self._request("POST", "/v2/orders", payload={k: v for k, v in order.items() if not k.startswith("_")})

    def option_tickers(self, coin: str) -> list[dict]:
        return self._request("GET", "/v2/tickers", params={"contract_types": "call_options,put_options",
                                                            "underlying_asset_symbols": coin})["result"]



def stops_by_symbol(open_orders: list[dict], held: list[OpenPosition]) -> dict[str, float]:
    sides = {p.symbol: p.size for p in held if p.symbol.endswith("USD") and "-" not in p.symbol}
    out: dict[str, float] = {}
    for o in open_orders:
        sym = o.get("product_symbol")
        if sym not in sides or not o.get("reduce_only") or o.get("stop_order_type") != "stop_loss_order":
            continue
        if o.get("state") not in ("open", "pending") or not o.get("stop_price"):
            continue
        long = sides[sym] > 0
        if (o.get("side") == "sell") != long:
            continue
        price = float(o["stop_price"])
        if sym not in out or (price > out[sym] if long else price < out[sym]):
            out[sym] = price
    return out


def futures_pnl(size: float, coin: str, spot: float, move_pct: float, stop: float | None = None) -> float:
    units = size * CONTRACT_SIZES[coin]
    end = spot * (1 + move_pct / 100)
    if stop is not None and ((size > 0 and end <= stop) or (size < 0 and end >= stop)):
        end = stop
    return units * (end - spot)



def stop_health(held: list[OpenPosition], open_orders: list[dict], marks: dict[str, float],
                recent: dict[str, list[tuple[float, float]]], near_pct: float = NEAR_PCT) -> list[dict]:
    pos = {p.symbol: p for p in held if p.symbol.endswith("USD") and "-" not in p.symbol}
    stops: dict[str, list[dict]] = {}
    for o in open_orders:
        sym = o.get("product_symbol") or ""
        if (o.get("reduce_only") and o.get("stop_order_type") == "stop_loss_order" and o.get("stop_price")
                and o.get("state") in ("open", "pending") and sym.endswith("USD") and "-" not in sym):
            stops.setdefault(sym, []).append(o)
    lines = []
    for sym in sorted(set(pos) | set(stops)):
        p, mark = pos.get(sym), marks.get(sym)
        if p is None:
            for o in stops[sym]:
                lines.append({"symbol": sym, "kind": "orphan", "status": "orphan", "stop_price": float(o["stop_price"]),
                              "side": o.get("side"), "order_id": o.get("id"), "text":
                              f"Stop {o.get('id')} on {sym} at {float(o['stop_price']):g}, but no {sym} position is open: "
                              f"it is reduce-only, so it does nothing unless you open one. You may want to cancel it in Delta."})
            continue
        long = p.size > 0
        closing = [o for o in stops.get(sym, []) if (o.get("side") == "sell") == long]
        word = "fall" if long else "rise"
        liq = p.liquidation_price
        if not closing:
            lines.append({"symbol": sym, "kind": "no_stop", "status": "no_stop", "position_lots": p.size,
                          "mark_price": mark, "liquidation_price": liq, "text":
                          f"{sym} {'long' if long else 'short'} {abs(p.size):g} lot(s) has no stop: on a {word} nothing "
                          f"closes it before Delta liquidates it" + (f" at {liq:,.2f}." if liq else ".")})
            continue
        for o in closing:
            stop = float(o["stop_price"])
            size = int(o.get("unfilled_size") or o.get("size") or 0)
            status, dist = stop_distance(o, mark) if mark else ("ok", None)
            beyond = bool(liq) and ((long and stop <= liq) or (not long and stop >= liq))
            hours = recent.get(sym, [])
            band = stop * (1 + near_pct / 100) if long else stop * (1 - near_pct / 100)
            near_hours = sum(1 for lo, hi in hours if (lo <= band if long else hi >= band))
            fired_hours = sum(1 for lo, hi in hours if (lo <= stop if long else hi >= stop))
            if beyond:
                status = "beyond_liquidation"
            elif status == "ok" and size < abs(p.size):
                status = "partial"
            parts = [f"Stop {o.get('id')} on {sym} at {stop:g}"]
            if dist is not None:
                parts.append(f"{dist:.2f}% from today's price {mark:,.2f}" if dist > 0 else
                             f"already passed by today's price {mark:,.2f}")
            parts.append(f"covers {size} of {abs(p.size):g} lot(s)")
            text = ", ".join(parts) + "."
            if beyond:
                text += f" It is past the liquidation price {liq:,.2f}, so Delta would liquidate the position first: it never fires."
            elif status == "near":
                text += f" Within {near_pct:g}%: an ordinary hour's move can reach it."
            elif status == "passed":
                text += " The price is already past it."
            if size < abs(p.size):
                text += f" {abs(p.size) - size:g} lot(s) have no stop."
            if hours:
                text += (f" In the last {len(hours)} hours the price came within {near_pct:g}% of it in {near_hours} "
                         f"and reached it in {fired_hours}.")
            lines.append({"symbol": sym, "kind": "stop", "status": status, "order_id": o.get("id"), "stop_price": stop,
                          "side": o.get("side"), "stop_lots": size, "position_lots": p.size, "mark_price": mark,
                          "distance_pct": dist, "liquidation_price": liq, "near_hours": near_hours,
                          "reached_hours": fired_hours, "hours_looked_at": len(hours), "text": text})
    return lines
