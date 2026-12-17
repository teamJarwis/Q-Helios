from dataclasses import dataclass, field

import numpy as np


@dataclass
class FallTogether:
    strategy_a: int
    strategy_b: int
    scenario_ids: list[int]
    message: str
    together_usd: float = 0.0


@dataclass
class PortfolioReport:
    scenario_ids: list[int]
    pnl_usd: list[float]
    pnl_pct: list[float]
    worst_scenario_id: int | None
    worst_pnl_usd: float | None
    strategy_worst_pct: dict[int, float]
    loss_correlation: list[list[float]] | None
    diversification_ratio: float | None
    fall_together: list[FallTogether] = field(default_factory=list)
    fall_together_total: int = 0
    candidate_warning: str | None = None
    worst_without_candidate_usd: float | None = None


def analyse(
    strategy_ids: list[int],
    strategy_names: list[str],
    amounts_usd: list[float],
    loss_pct: np.ndarray,
    scenario_ids: list[int],
    scenario_names: list[str],
    threshold_pct: float = 20.0,
    candidate_index: int | None = None,
    max_pairs: int = 5,
) -> PortfolioReport:
    pct = np.asarray(loss_pct, dtype=float)
    amounts = np.asarray(amounts_usd, dtype=float)
    has_data = ~np.isnan(pct).all(axis=1)
    pct0 = np.nan_to_num(pct, nan=0.0)

    usd = amounts[:, None] * pct0 / 100.0
    total = usd.sum(axis=0)
    invested = amounts[has_data].sum()
    total_pct = total / invested * 100.0 if invested > 0 else np.zeros_like(total)

    worst_i = int(np.argmin(total)) if total.size else None
    strategy_worst = {
        sid: float(np.nanmin(pct[i])) for i, sid in enumerate(strategy_ids) if has_data[i]
    }

    own_worst_sum = usd.min(axis=1).sum() if usd.size else 0.0
    ratio = None
    if worst_i is not None and own_worst_sum < 0:
        ratio = round(float(total[worst_i] / own_worst_sum), 3)

    correlation = None
    if len(scenario_ids) >= 3 and has_data.sum() >= 2:
        with np.errstate(invalid="ignore", divide="ignore"):
            c = np.corrcoef(pct0)
        correlation = np.round(np.nan_to_num(c, nan=0.0), 3).tolist()

    bad = pct0 <= -threshold_pct
    both = bad[:, None, :] & bad[None, :, :]
    pairs: list[FallTogether] = []
    n = len(strategy_ids)
    for a in range(n):
        for b in range(a + 1, n):
            hits = np.flatnonzero(both[a, b])
            if hits.size:
                joint = usd[a, hits] + usd[b, hits]
                order = hits[np.argsort(joint)]
                names = ", ".join(scenario_names[s] for s in order[:3])
                more = f" and {hits.size - 3} more" if hits.size > 3 else ""
                together = float(joint.min())
                pairs.append(FallTogether(
                    strategy_a=strategy_ids[a],
                    strategy_b=strategy_ids[b],
                    scenario_ids=[scenario_ids[s] for s in order],
                    message=(f"{strategy_names[a]} and {strategy_names[b]} would both lose "
                             f"{threshold_pct:g}% or more on: {names}{more}. Together that's "
                             f"about ${abs(together):,.0f} on the worst of those days."),
                    together_usd=round(together, 2),
                ))
    pairs.sort(key=lambda p: p.together_usd)

    report = PortfolioReport(
        scenario_ids=list(scenario_ids),
        pnl_usd=[round(float(x), 2) for x in total],
        pnl_pct=[round(float(x), 2) for x in total_pct],
        worst_scenario_id=scenario_ids[worst_i] if worst_i is not None else None,
        worst_pnl_usd=round(float(total[worst_i]), 2) if worst_i is not None else None,
        strategy_worst_pct={k: round(v, 2) for k, v in strategy_worst.items()},
        loss_correlation=correlation,
        diversification_ratio=ratio,
        fall_together=pairs[:max_pairs],
        fall_together_total=len(pairs),
    )

    if candidate_index is not None:
        cid = strategy_ids[candidate_index]
        clashes = [p for p in pairs if cid in (p.strategy_a, p.strategy_b)]
        without = np.delete(usd, candidate_index, axis=0).sum(axis=0)
        report.worst_without_candidate_usd = round(float(without.min()), 2) if without.size else None
        if not has_data[candidate_index]:
            report.candidate_warning = (
                f"There isn't enough data to crash-test {strategy_names[candidate_index]}."
            )
        elif clashes:
            report.candidate_warning = " ".join(p.message for p in clashes)
    return report
