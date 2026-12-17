import argparse
import csv
import re
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import httpx

from app.data_sources.delta import parse_expiry
from app.schemas.position import PositionCreate
from app.schemas.strategy import StrategyCreate

BASE_URL = "https://cdn.india.deltaex.org"
WORST_OF = 30
DATA_DIR = Path(__file__).resolve().parents[2] / "data"


class DeltaStrategyError(RuntimeError):
    pass


def _get(client: httpx.Client, path: str, **params) -> dict:
    response = client.get(path, params=params)
    response.raise_for_status()
    body = response.json()
    if not body.get("success"):
        raise DeltaStrategyError(f"Delta returned an error for {path}: {body.get('error')}")
    return body


def fetch_all(client: httpx.Client | None = None) -> list[dict]:
    own_client = client is None
    client = client or httpx.Client(base_url=BASE_URL, timeout=60,
                                     headers={"User-Agent": "q-helios-backend"})
    try:
        strategies = _get(client, "/v2/strategies")["result"]
        ids = ",".join(str(s["id"]) for s in strategies)
        weekly = {a["strategy_id"]: a for a in _get(
            client, "/v2/strategies/live_analytics", duration="7d", sort_by="returns", strategy_ids=ids
        )["result"]}
        for s in strategies:
            s["analytics_7d"] = weekly.get(s["id"])
            s["trades"] = _get(client, "/v2/strategies/trades", strategy_id=s["id"])["result"]
        return strategies
    finally:
        if own_client:
            client.close()



def symbol_info(symbol: str) -> dict:
    match = re.fullmatch(r"([CP])-([A-Z0-9]+)-(\d+(?:\.\d+)?)-(\d{6})", symbol)
    if match:
        kind, underlying, strike, _ = match.groups()
        return {"contract_type": "call" if kind == "C" else "put", "underlying": underlying,
                "strike": Decimal(strike), "expiry": parse_expiry(symbol)}
    return {"contract_type": "future", "underlying": symbol.removesuffix("USD"),
            "strike": None, "expiry": None}


def _when(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def trade_to_positions(trade: dict) -> list[dict]:
    fills_by_symbol = defaultdict(list)
    for fill in trade.get("fills") or []:
        fills_by_symbol[fill["product_symbol"]].append(fill)

    positions = []
    for symbol, fills in fills_by_symbol.items():
        fills.sort(key=lambda f: f["created_at"])
        opening_side = fills[0]["side"]
        opens = [f for f in fills if f["side"] == opening_side]
        closes = [f for f in fills if f["side"] != opening_side]
        size = sum(Decimal(f["size"]) for f in opens)
        closed_size = sum(Decimal(f["size"]) for f in closes)
        if size <= 0:
            continue
        entry = sum(Decimal(f["size"]) * Decimal(f["price"]) for f in opens) / size
        positions.append({
            "symbol": symbol,
            **symbol_info(symbol),
            "side": "long" if opening_side == "buy" else "short",
            "quantity_lots": size,
            "entry_price": round(entry, 8),
            "opened_at": _when(opens[0]["created_at"]),
            "closed_at": _when(closes[-1]["created_at"]) if closes and closed_size >= size else None,
            "pnl_pct": Decimal(trade["roi"]) if trade.get("roi") is not None else None,
            "source": "published",
        })
    return positions


def _leverage(tags: list[str]) -> Decimal | None:
    for tag in tags:
        match = re.fullmatch(r"(\d+(?:\.\d+)?)x leverage", tag.strip(), re.IGNORECASE)
        if match:
            return Decimal(match.group(1))
    return None


def strategy_row(s: dict, positions: list[dict]) -> dict:
    tags = [t for t in s.get("tags") or [] if t]
    lowered = [t.lower() for t in tags]
    instrument = "options" if "options" in lowered else "futures"
    underlyings = sorted({p["underlying"] for p in positions})
    underlying = underlyings[0] if len(underlyings) == 1 else (s["name"].split()[0].upper())
    style = next((t for t in tags[1:] if not re.search(r"leverage|reinvested", t, re.IGNORECASE)), None)

    trades = sorted(s.get("trades") or [], key=lambda t: t["trade_id"])[-WORST_OF:]
    rois = [Decimal(t["roi"]) for t in trades if t.get("roi") is not None]
    weekly = s.get("analytics_7d") or {}
    if not weekly.get("no_of_trades"):
        weekly = {}
    stats = s.get("stats") or {}

    row = StrategyCreate(
        name=s["name"],
        provider=(s.get("creator_details") or {}).get("name") or "unknown",
        underlying=underlying,
        instrument_type=instrument,
        style=style.lower() if style else None,
        leverage=_leverage(tags),
        tags=tags,
        subscribers=stats.get("subscribers"),
        total_subscribed_usd=stats.get("aum"),
        returns_7d_pct=weekly.get("roi"),
        drawdown_pct=weekly.get("max_drawdown"),
        worst_trade_pct=min(rois) if rois else None,
    )
    return row.model_dump()


def build_rows(strategies: list[dict]) -> list[tuple[dict, list[dict]]]:
    result = []
    for s in strategies:
        positions = [PositionCreate(**p).model_dump()
                     for t in s.get("trades") or [] for p in trade_to_positions(t)]
        result.append((strategy_row(s, positions), positions))
    return result



def write_csvs(rows: list[tuple[dict, list[dict]]], folder: Path = DATA_DIR) -> tuple[Path, Path]:
    folder.mkdir(exist_ok=True)
    strategies_file, positions_file = folder / "strategies.csv", folder / "positions.csv"
    strategy_fields = list(rows[0][0]) if rows else []
    with strategies_file.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=strategy_fields)
        writer.writeheader()
        for strategy, _ in rows:
            writer.writerow({**strategy, "tags": "; ".join(strategy["tags"])})
    with positions_file.open("w", newline="", encoding="utf-8") as f:
        writer = None
        for strategy, positions in rows:
            for p in positions:
                if writer is None:
                    writer = csv.DictWriter(f, fieldnames=["strategy", *p])
                    writer.writeheader()
                writer.writerow({"strategy": strategy["name"], **p})
    return strategies_file, positions_file


def save(db, rows: list[tuple[dict, list[dict]]]) -> None:
    from sqlalchemy import delete, select

    from app.database.models import Position, Strategy

    for data, positions in rows:
        strategy = db.scalars(select(Strategy).where(Strategy.name == data["name"])).first()
        if strategy is None:
            strategy = Strategy(**data)
            db.add(strategy)
            db.flush()
        else:
            for field, value in data.items():
                setattr(strategy, field, value)
        db.execute(delete(Position).where(
            Position.strategy_id == strategy.id, Position.source == "published"))
        db.add_all(Position(strategy_id=strategy.id, **p) for p in positions)
    db.commit()


def _pct(value) -> str:
    return "no data" if value is None else f"{float(value):.2f}%"


def main() -> None:
    parser = argparse.ArgumentParser(description="Load Delta Algo Marketplace strategies into Neon.")
    parser.add_argument("--dry-run", action="store_true",
                        help="only write data/strategies.csv and data/positions.csv; don't touch Neon")
    args = parser.parse_args()

    rows = build_rows(fetch_all())
    strategies_file, positions_file = write_csvs(rows)
    for strategy, positions in rows:
        open_now = sum(1 for p in positions if p["closed_at"] is None)
        print(f"  {strategy['name']:<34} {strategy['underlying']:<5} {strategy['instrument_type']:<8} "
              f"7d {_pct(strategy['returns_7d_pct']):>8}  {len(positions):>4} legs"
              + (f", {open_now} open now" if open_now else ""))
    print(f"Wrote {strategies_file} and {positions_file}")

    if args.dry_run:
        print("Dry run: nothing saved to Neon.")
        return
    from app.database.connection import SessionLocal
    with SessionLocal() as db:
        save(db, rows)
    print(f"Saved {len(rows)} strategies and {sum(len(p) for _, p in rows)} positions to Neon.")


if __name__ == "__main__":
    main()
