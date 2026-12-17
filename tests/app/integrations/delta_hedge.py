from dataclasses import dataclass
from datetime import datetime

from app.data_sources.delta import parse_expiry
from app.engines.crash_test import CONTRACT_SIZES

OPTION_COINS = ("BTC", "ETH")
MIN_HOURS = 24


@dataclass
class HedgeChoice:
    coin: str
    lots: int
    position_side: str
    ticker: dict | None
    reason: str

    @property
    def kind(self) -> str:
        return "put" if self.position_side == "long" else "call"


def net_futures_lots(held) -> dict[str, float]:
    out: dict[str, float] = {}
    for p in held:
        if p.symbol.endswith("USD") and "-" not in p.symbol:
            coin = p.symbol.removesuffix("USD")
            out[coin] = out.get(coin, 0.0) + p.size
    return {c: v for c, v in out.items() if v != 0}


def ask(ticker: dict) -> float | None:
    best = (ticker.get("quotes") or {}).get("best_ask")
    try:
        value = float(best)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def pick_option(tickers: list[dict], coin: str, kind: str, spot: float, protect_pct: float,
                now: datetime, min_hours: float = MIN_HOURS) -> tuple[dict | None, str]:
    wanted = "put_options" if kind == "put" else "call_options"
    usable = []
    for t in tickers:
        if t.get("contract_type") != wanted or f"-{coin}-" not in t.get("symbol", ""):
            continue
        expiry = parse_expiry(t["symbol"])
        if expiry is None or (expiry - now).total_seconds() < min_hours * 3600 or ask(t) is None:
            continue
        usable.append((expiry, float(t["strike_price"]), t))
    if not usable:
        return None, f"No {coin} {kind} on Delta expires {min_hours:g}+ hours from now with a price to buy at."
    line = spot * (1 - protect_pct / 100) if kind == "put" else spot * (1 + protect_pct / 100)
    for first in sorted({e for e, _, _ in usable}):
        same_day = [(k, t) for e, k, t in usable if e == first]
        fits = [(k, t) for k, t in same_day if (k <= line if kind == "put" else k >= line)]
        if fits:
            strike, t = (max if kind == "put" else min)(fits, key=lambda x: x[0])
            break
    else:
        side = "at or below" if kind == "put" else "at or above"
        return None, f"No {coin} {kind} expiring {min_hours:g}+ hours from now has a strike {side} {line:,.0f}."
    return t, (f"{coin} {kind} at {strike:,.0f}, about {abs(strike / spot - 1) * 100:.1f}% from today's {spot:,.0f}, "
               f"expiring {first:%d %b} 17:30 IST (the nearest date at least {min_hours:g} hours away with such a strike).")


def choose(held, tickers_by_coin: dict[str, list[dict]], spots: dict[str, float], protect_pct: float,
           now: datetime) -> list[HedgeChoice]:
    out = []
    for coin, lots in sorted(net_futures_lots(held).items()):
        side = "long" if lots > 0 else "short"
        n = int(round(abs(lots)))
        if coin not in OPTION_COINS:
            out.append(HedgeChoice(coin, n, side, None, f"Delta has no {coin} options, so this position can't be hedged "
                                                        f"with one (a stop-loss still can)."))
            continue
        kind = "put" if side == "long" else "call"
        ticker, reason = pick_option(tickers_by_coin.get(coin, []), coin, kind, spots[coin], protect_pct, now)
        out.append(HedgeChoice(coin, n, side, ticker, reason))
    return out


def order_for(choice: HedgeChoice) -> dict:
    t = choice.ticker
    return {"product_id": int(t["product_id"]), "product_symbol": t["symbol"], "size": choice.lots, "side": "buy",
            "order_type": "limit_order", "limit_price": str(ask(t)), "time_in_force": "ioc"}


def cost_usd(choice: HedgeChoice) -> float:
    return ask(choice.ticker) * choice.lots * CONTRACT_SIZES[choice.coin]
