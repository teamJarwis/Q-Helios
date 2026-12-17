import time
from dataclasses import asdict

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.database.models import RiskCard, Strategy
from app.engines.integrated import score_all
from app.engines.runner import MarketCache, load_scenarios, load_strategies


def save_cards(db: Session, cards) -> None:
    rows = [asdict(card) for card in cards]
    if rows:
        stmt = insert(RiskCard).values(rows)
        db.execute(stmt.on_conflict_do_update(
            index_elements=[RiskCard.strategy_id],
            set_={k: stmt.excluded[k] for k in rows[0] if k != "strategy_id"},
        ))
    db.commit()


def run(db: Session, strategy_ids: list[int] | None = None):
    ids = strategy_ids or list(db.scalars(select(Strategy.id)).all())
    strategies = list(load_strategies(db, ids).values())
    scenarios = load_scenarios(db, None)
    cache = MarketCache(db, "1h")
    cards = score_all(strategies, scenarios, cache)
    save_cards(db, cards)
    return cards, strategies, cache


def main() -> None:
    from app.database.connection import SessionLocal

    started = time.perf_counter()
    with SessionLocal() as db:
        cards, strategies, cache = run(db)
        names = {s.id: s.name for s in strategies}
        for card in sorted(cards, key=lambda c: c.es_99_pct if c.es_99_pct is not None else 0):
            es = f"{card.es_99_pct:7.1f}%" if card.es_99_pct is not None else "     — "
            worst = f"{card.worst_scenario_loss_pct:7.1f}%" if card.worst_scenario_loss_pct is not None else "     — "
            print(f"{names[card.strategy_id][:32]:32} ES99 {es}  worst scenario {worst}  side {card.model_side or '-'}")
    print(f"Scored {len(cards)} strategies in {time.perf_counter() - started:.1f}s "
          f"(engine maths {cache.engine_seconds:.1f}s); risk cards saved.")


if __name__ == "__main__":
    main()
