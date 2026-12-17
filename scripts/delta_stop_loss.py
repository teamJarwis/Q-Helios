import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply a fired stop-loss rule as stop-loss orders in Delta.")
    parser.add_argument("--subscriber", type=int, required=True, help="your subscriber id in Q-Helios")
    parser.add_argument("--strategy", required=True, help="strategy id or exact name")
    parser.add_argument("--symbols", nargs="+", required=True, help="your positions from this subscription")
    parser.add_argument("--send", action="store_true", help="really place the orders (default: print only)")
    parser.add_argument("--live", action="store_true", help="your real account instead of Delta's demo account")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    import app.core.config
    from sqlalchemy import select

    from app.api.rules import check_rules
    from app.database.connection import SessionLocal
    from app.database.models import Strategy, Subscription
    from app.integrations.delta_orders import LIVE_URL, TESTNET_URL, DeltaClient, plan_changes, stop_distance, stop_orders
    from app.schemas.rule import RuleCheckRequest

    with SessionLocal() as db:
        strategy = (db.get(Strategy, int(args.strategy)) if args.strategy.isdigit()
                    else db.scalars(select(Strategy).where(Strategy.name == args.strategy)).first())
        if strategy is None:
            sys.exit(f"No strategy {args.strategy!r} in Q-Helios.")
        subscription = db.scalars(select(Subscription).where(
            Subscription.subscriber_id == args.subscriber, Subscription.strategy_id == strategy.id)).first()
        if subscription is None:
            sys.exit(f"Subscriber {args.subscriber} isn't subscribed to {strategy.name} in Q-Helios.")
        checked = check_rules(RuleCheckRequest(subscriber_id=args.subscriber), db)
        fired = [r for r in checked.results if r.strategy_id == strategy.id and r.slider_pct is not None]
        amount = float(subscription.amount_usd)
    if not fired:
        sys.exit(f"None of your stop_loss rules fired for {strategy.name}, so there's nothing to apply.")
    rule = min(fired, key=lambda r: r.slider_pct)
    print(f"Your rule fired: {rule.message}\n")
    print(f"Slider: {rule.slider_pct:g}% of ${amount:,.0f} subscribed = at most ${amount * rule.slider_pct / 100:,.2f} lost.")

    key, secret = os.getenv("DELTA_API_KEY"), os.getenv("DELTA_API_SECRET")
    if not key or not secret:
        sys.exit("Put DELTA_API_KEY and DELTA_API_SECRET in .env.local to read your positions from Delta.")
    client = DeltaClient(key, secret, LIVE_URL if args.live else TESTNET_URL)
    where = "your REAL account" if args.live else "Delta's demo account (testnet)"
    try:
        held = {p.symbol: p for p in client.open_positions()}
    except RuntimeError as err:
        if "ip_not_whitelisted" in str(err):
            ip = err.args[0].split("'client_ip': '")[-1].split("'")[0] if "client_ip" in str(err) else "your new one"
            sys.exit(f"Delta refused: your internet address ({ip}) isn't on this API key's whitelist. Home and mobile "
                     f"internet addresses change now and then: add it to the key on Delta's API keys page "
                     f"(Settings > API Keys > edit), then run this again. Nothing was sent.")
        sys.exit(f"{err}. Nothing was sent.")
    missing = [s for s in args.symbols if s not in held]
    if missing:
        sys.exit(f"Not open in {where}: {', '.join(missing)}. Nothing was sent.")
    try:
        orders = stop_orders([held[s] for s in args.symbols], amount, rule.slider_pct)
    except ValueError as err:
        sys.exit(f"Can't build the orders: {err} Nothing was sent.")

    print(f"\nOrders for {where} (each can only close its position):")
    for o in orders:
        print(f"   {o['side']} {o['size']} {o['product_symbol']} if its mark price reaches {o['stop_price']} "
              f"(its share of the loss: ${o['_allowed_loss_usd']:,.2f})")
        if o["_beyond_liquidation"]:
            print(f"   Delta liquidates this position at {o['_liquidation_price']:g}, before this stop is reached, so the "
                  f"stop would never fire. Your position is smaller (or more leveraged) than the ${amount:,.0f} you "
                  f"subscribed with: lower the slider or the amount, or add margin.")
    beyond = [o["product_symbol"] for o in orders if o["_beyond_liquidation"]]
    if beyond and args.send:
        sys.exit(f"Not sent: the stop for {', '.join(beyond)} is past its liquidation price and would never fire.")
    passed = []
    for o in orders:
        where_now, gap = stop_distance(o, client.mark_price(o["product_symbol"]))
        if where_now == "passed":
            passed.append(o["product_symbol"])
            print(f"   {o['product_symbol']}: the price is already past this stop ({abs(gap):.2f}% beyond it), "
                  f"so it would close the position at once, at today's price.")
        elif where_now == "near":
            print(f"   {o['product_symbol']}: the stop is only {gap:.2f}% from today's price; a normal hour's move "
                  f"can reach it and close the position soon.")
        else:
            print(f"   {o['product_symbol']}: the price must move {gap:.2f}% against you to reach this stop.")
    if passed and args.send:
        sys.exit(f"Not sent: the price is already past the stop for {', '.join(passed)}. To close the position "
                 f"now, do it yourself in Delta; or choose a bigger slider. Nothing was sent.")
    marks = {o["product_symbol"]: client.mark_price(o["product_symbol"]) for o in orders}
    plans = plan_changes(orders, client.open_orders(), marks)
    print()
    for p in plans:
        o, old = p["order"], p["old"]
        if p["action"] == "keep":
            held = old[0].get("stop_price")
            note = "" if float(held) == float(o["stop_price"]) else f" at {held}, closer to today's price than asked"
            print(f"   {o['product_symbol']}: this stop is already in Delta (order id {old[0]['id']}){note}, nothing to send.")
        elif p["action"] == "replace":
            print(f"   {o['product_symbol']}: will cancel {len(old)} older stop(s) at "
                  f"{', '.join(str(x.get('stop_price')) for x in old)} and place the one above.")
        else:
            print(f"   {o['product_symbol']}: no stop there yet, will place it.")
    todo = [p for p in plans if p["action"] != "keep"]
    if not todo:
        print("\nEverything is already in place: nothing to send.")
        return
    if not args.send:
        print("\nNothing sent (add --send to do this).")
        return
    if args.live and input("\nType YES to change these orders in your REAL Delta account: ").strip() != "YES":
        print("Cancelled: nothing sent.")
        return
    for p in todo:
        for old in p["old"]:
            client.cancel(old)
            print(f"cancelled: older stop {old['id']} on {old['product_symbol']}")
        result = client.place(p["order"])
        print(f"placed: {p['order']['product_symbol']} (order id {result['result'].get('id')})")


if __name__ == "__main__":
    main()
