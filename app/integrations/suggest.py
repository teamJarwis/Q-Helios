import math

from app.integrations.autopilot import current_stop, swing_stop
from app.integrations.delta_orders import CONTRACT_SIZES, OpenPosition
from app.integrations.take_profit import AGGRESSIVE_HOURS, target_for

STOP_HOURS = 24
CHART_HOURS = AGGRESSIVE_HOURS + 1
TARGETS = (("short_term", "Quick exit"), ("balanced", "1:1 with the stop"), ("aggressive", "Let it run"))


def _step(price: float) -> float:
    return 1.0 if price >= 1000 else 0.01 if price >= 10 else 0.0001


def _round(price: float, down: bool) -> float:
    step = _step(price)
    n = math.floor(price / step) if down else math.ceil(price / step)
    return round(n * step, 4)


def futures(held: list[OpenPosition]) -> list[OpenPosition]:
    return [p for p in held if p.size and p.symbol.endswith("USD") and "-" not in p.symbol and p.asset in CONTRACT_SIZES]


def suggestions(held: list[OpenPosition], orders: list[dict], marks: dict[str, float],
                charts: dict[str, list[tuple[float, float]]]) -> list[dict]:
    out = []
    for p in futures(held):
        long, mark, chart = p.size > 0, marks.get(p.symbol), charts.get(p.symbol) or []
        units = abs(p.size) * CONTRACT_SIZES[p.asset]
        row = {"symbol": p.symbol, "side": "long" if long else "short", "lots": abs(p.size), "entry_price": p.entry_price,
               "mark_price": mark, "liquidation_price": p.liquidation_price,
               "current_stop": current_stop(p, orders, None), "stop_price": None, "stop_loss_usd": None,
               "stop_why": "", "warning": None, "targets": []}
        try:
            raw = swing_stop(long, chart, STOP_HOURS)
        except ValueError as err:
            row["stop_why"] = f"No stop worked out: {err}."
            out.append(row)
            continue
        stop = _round(raw, down=long)
        row["stop_price"] = stop
        row["stop_loss_usd"] = round(abs(p.entry_price - stop) * units, 2) * (-1 if (stop < p.entry_price) == long else 1)
        row["stop_why"] = (f"just {'under the lowest' if long else 'over the highest'} price of the last {STOP_HOURS} hours, "
                           f"with half an hour's usual swing as room")
        liq = p.liquidation_price
        if mark and ((long and stop >= mark) or (not long and stop <= mark)):
            row["warning"] = "The price is already past this stop: it would close the position at once. Close it yourself if you want out."
        elif liq and ((long and stop <= liq) or (not long and stop >= liq)):
            row["warning"] = f"Delta would liquidate at {liq:,.1f} before this stop fires. Add margin or use a tighter stop."
        if mark:
            for style, label in TARGETS:
                price, lots, why = target_for(style, p, mark, chart, stop)
                if price is None:
                    continue
                price = _round(price, down=long)
                gain = round((price - p.entry_price) * (1 if long else -1) * lots * CONTRACT_SIZES[p.asset], 2)
                row["targets"].append({"style": style, "label": label, "price": price, "lots": lots, "gain_usd": gain, "why": why})
        out.append(row)
    return out
