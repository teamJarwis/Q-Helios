from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path

from app.alerts import telegram
from app.core.safe_write import write_text_atomic
from app.engines.crash_test import CONTRACT_SIZES
from app.core.paths import STATE_DIR

log = logging.getLogger("q-helios.position-watch")
STATE_FILE = STATE_DIR / "position_watch.json"
MOVE_PCT = 1.0
MOVE_SECONDS = 600
NEAR = 0.003


def enabled() -> bool:
    return os.getenv("QH_POSITION_ALERTS", "1").strip() not in ("0", "false", "off", "no") and telegram.configured()


def _price(v: float) -> str:
    return f"{v:,.1f}" if abs(v) >= 100 else f"{v:,.4f}".rstrip("0").rstrip(".")


def _side(size: float) -> str:
    return "LONG" if size > 0 else "SHORT"


def _lots(size: float) -> str:
    n = abs(size)
    return f"{n:g} lot" + ("" if n == 1 else "s")


def _pick(size: float, orders: list[dict], sym: str, kind: str, mark: float | None) -> float | None:
    prices = []
    for o in orders:
        if (o.get("product_symbol") == sym and o.get("reduce_only") and o.get("stop_order_type") == kind
                and o.get("state", "pending") in ("open", "pending") and o.get("stop_price")):
            prices.append(float(o["stop_price"]))
    if not prices:
        return None
    if mark is None:
        return prices[0]
    long = size > 0
    if kind == "stop_loss_order":
        return max(prices) if long else min(prices)
    return min(prices) if long else max(prices)


def snapshot(held: list, orders: list[dict], marks: dict[str, float]) -> dict[str, dict]:
    out = {}
    for p in held:
        if not p.size or not p.symbol.endswith("USD") or "-" in p.symbol:
            continue
        m = marks.get(p.symbol)
        out[p.symbol] = {"size": p.size, "entry": p.entry_price, "mark": m,
                         "stop": _pick(p.size, orders, p.symbol, "stop_loss_order", m),
                         "tp": _pick(p.size, orders, p.symbol, "take_profit_order", m)}
    return out


def _gap(price: float, mark: float | None) -> str:
    if not mark:
        return ""
    pct = (price - mark) / mark * 100
    return f" ({abs(pct):.1f}% {'above' if pct > 0 else 'below'} the price)"


def _lines(s: dict) -> str:
    stop = (f"Stop-loss: {_price(s['stop'])}{_gap(s['stop'], s['mark'])}" if s["stop"]
            else "Stop-loss: none set, nothing protects this position")
    tp = f"Profit line: {_price(s['tp'])}{_gap(s['tp'], s['mark'])}" if s["tp"] else "Profit line: none set"
    return f"{stop}\n{tp}"


def _opened(sym: str, s: dict) -> str:
    return (f"{sym}: you opened a {_side(s['size'])} position of {_lots(s['size'])} at {_price(s['entry'])} "
            f"(Delta demo account).\n{_lines(s)}")


def _closed(sym: str, last: dict) -> str:
    size, entry, mark, stop, tp = last["size"], last["entry"], last["mark"], last["stop"], last["tp"]
    long = size > 0
    if mark is None:
        why = "I couldn't see the last price."
    elif stop and ((long and mark <= stop * (1 + NEAR)) or (not long and mark >= stop * (1 - NEAR))):
        why = f"It looks like your stop-loss at {_price(stop)} was hit."
    elif tp and ((long and mark >= tp * (1 - NEAR)) or (not long and mark <= tp * (1 + NEAR))):
        why = f"It looks like your profit line at {_price(tp)} was reached."
    else:
        why = "It wasn't near your stop-loss or profit line, so it was probably sold or closed by hand."
    result = ""
    if mark is not None:
        asset = sym.removesuffix("USD")
        usd = (mark - entry) * size * CONTRACT_SIZES.get(asset, 0)
        move = (mark - entry) / entry * 100 * (1 if long else -1)
        result = (f"\nLast price I saw: {_price(mark)}. About {'+' if usd >= 0 else '-'}${abs(usd):,.2f} "
                  f"({move:+.1f}% on the price move, before fees).") if CONTRACT_SIZES.get(asset) else \
                 f"\nLast price I saw: {_price(mark)} ({move:+.1f}% on the price move, before fees)."
    return f"{sym}: your {_side(size)} position of {_lots(size)} (entered at {_price(entry)}) is closed.\n{why}{result}"


def _moved(old: float | None, new: float | None) -> bool:
    return old is not None and new is not None and old > 0 and abs(new - old) / old * 100 >= MOVE_PCT


def compare(prev: dict[str, dict], now: dict[str, dict], when: float) -> tuple[list[str], dict[str, dict]]:
    msgs, state = [], {}
    for sym, s in now.items():
        old = prev.get(sym)
        if old is None:
            msgs.append(_opened(sym, s))
            state[sym] = {**s, "told_stop": s["stop"], "told_tp": s["tp"], "told_at": when}
            continue
        told_stop, told_tp, told_at = old.get("told_stop"), old.get("told_tp"), old.get("told_at", 0)
        said = False
        if s["size"] != old["size"]:
            msgs.append(f"{sym}: your position changed from {_lots(old['size'])} to {_lots(s['size'])} "
                        f"({_side(s['size'])}, entry {_price(s['entry'])}).\n{_lines(s)}")
            told_stop, told_tp, said = s["stop"], s["tp"], True
        else:
            calm = when - told_at >= MOVE_SECONDS
            if s["stop"] is None and told_stop is not None:
                msgs.append(f"{sym}: warning, your stop-loss is gone and nothing protects your {_side(s['size'])} "
                            f"position now.\nProfit line: {_price(s['tp']) if s['tp'] else 'none set'}")
                told_stop, said = None, True
            elif s["stop"] is not None and (told_stop is None or (calm and _moved(told_stop, s["stop"]))):
                verb = "is set at" if told_stop is None else "moved to"
                msgs.append(f"{sym}: your stop-loss {verb} {_price(s['stop'])}{_gap(s['stop'], s['mark'])}.")
                told_stop, said = s["stop"], True
            if s["tp"] is None and told_tp is not None:
                msgs.append(f"{sym}: your profit line at {_price(told_tp)} is gone.")
                told_tp, said = None, True
            elif s["tp"] is not None and (told_tp is None or (calm and _moved(told_tp, s["tp"]))):
                verb = "is set at" if told_tp is None else "moved to"
                msgs.append(f"{sym}: your profit line {verb} {_price(s['tp'])}{_gap(s['tp'], s['mark'])}.")
                told_tp, said = s["tp"], True
        state[sym] = {**s, "told_stop": told_stop, "told_tp": told_tp, "told_at": when if said else told_at}
    for sym, old in prev.items():
        if sym not in now:
            msgs.append(_closed(sym, old))
    return msgs, state


def _load(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def run(client, send=telegram.send, path: Path | None = None, now: float | None = None) -> list[str]:
    path = path or STATE_FILE
    when = time.time() if now is None else now
    held, orders = client.open_positions(), client.open_orders()
    syms = sorted({p.symbol for p in held if p.size and p.symbol.endswith("USD") and "-" not in p.symbol})
    snap = snapshot(held, orders, {s: client.mark_price(s) for s in syms})
    prev = _load(path)
    if prev is None:
        write_text_atomic(path, json.dumps({s: {**v, "told_stop": v["stop"], "told_tp": v["tp"], "told_at": when}
                                            for s, v in snap.items()}))
        return []
    msgs, state = compare(prev, snap, when)
    for m in msgs:
        send(m + "\n\n(Q-Helios: your Delta demo account. Facts, not advice.)")
    write_text_atomic(path, json.dumps(state))
    return msgs


def tick() -> None:
    if not enabled():
        return
    from app.api import autopilot as api

    try:
        run(api.client_dep())
    except Exception as err:
        log.warning("position alerts: skipped this minute: %s", str(getattr(err, "detail", None) or err)[:200])
