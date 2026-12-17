from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query

from app.evaluation import check_accuracy as ca
from app.schemas.accuracy import AccuracyReport, AccuracySummary, StrategyAccuracy, TradeAccuracy

router = APIRouter(tags=["Accuracy"])

TARGET_PCT = 100.0 * ca.CALIBRATION

EXPLANATION = (
    "Every finished Marketplace trade was re-run through the crash-test engine with its coin's real move "
    "(1-minute prices at the open and close where stored) and compared with the ROI Delta published. "
    "Each strategy's older half of trades is only used to learn (its margin share and the calibrated range); "
    "the scores are on the newer half, which the check had never seen. 'In range' means Delta's real result "
    f"fell inside our range, give or take {ca.SLACK} points for rounding and fees. "
    "The 'calibrated' range adds the middle 80% of the engine's misses on the older trades."
)


def _load() -> tuple[list[ca.TradeCheck], datetime] | None:
    path = ca.RESULTS_CSV
    if not path.exists():
        return None
    checked_at = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    return ca.read_csv(path), checked_at


def _inside(t: ca.TradeCheck) -> bool:
    return t.low_roi_pct - ca.SLACK <= t.actual_roi_pct <= t.high_roi_pct + ca.SLACK


@router.get("/accuracy", response_model=AccuracyReport)
def accuracy():
    loaded = _load()
    if loaded is None:
        return AccuracyReport(
            available=False, target_pct=TARGET_PCT, slack_pts=ca.SLACK,
            explanation="The accuracy check hasn't been run yet: run python -m app.evaluation.check_accuracy.")
    rows, checked_at = loaded
    tested = [t for t in rows if t.role == "test"]
    names = sorted({t.strategy for t in rows})
    strategies = [
        StrategyAccuracy(strategy=name, trades_checked=sum(t.strategy == name for t in rows),
                         **ca.summary([t for t in tested if t.strategy == name]))
        for name in names
    ]
    return AccuracyReport(
        available=True, checked_at=checked_at, target_pct=TARGET_PCT, slack_pts=ca.SLACK,
        overall=AccuracySummary(**ca.summary(tested)),
        longer_trades=AccuracySummary(**ca.summary([t for t in tested if t.hours >= ca.LONG_TRADE_HOURS])),
        strategies=strategies, explanation=EXPLANATION,
    )


@router.get("/accuracy/trades", response_model=list[TradeAccuracy])
def accuracy_trades(
    strategy: str | None = Query(default=None, description="Only this strategy (exact name)"),
    limit: int = Query(default=500, ge=1, le=5000),
):
    loaded = _load()
    if loaded is None:
        return []
    tested = [t for t in loaded[0] if t.role == "test"]
    if strategy is not None:
        tested = [t for t in tested if t.strategy == strategy]
        if not tested:
            raise HTTPException(status_code=404, detail=f"No checked trades for a strategy called '{strategy}'.")
    tested.sort(key=lambda t: t.opened_at, reverse=True)
    return [
        TradeAccuracy(
            strategy=t.strategy, opened_at=t.opened_at, closed_at=t.closed_at, hours=t.hours,
            move_pct=t.move_pct, method=t.method, prices=t.prices,
            predicted_roi_pct=round(t.predicted_roi_pct, 3), low_roi_pct=round(t.low_roi_pct, 3),
            high_roi_pct=round(t.high_roi_pct, 3),
            calibrated_low_pct=None if t.calibrated_low_pct is None else round(t.calibrated_low_pct, 3),
            calibrated_high_pct=None if t.calibrated_high_pct is None else round(t.calibrated_high_pct, 3),
            actual_roi_pct=t.actual_roi_pct, inside_range=_inside(t),
        )
        for t in tested[:limit]
    ]
