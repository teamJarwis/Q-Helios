from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

TREND_PCT = 5.0
TRAIN_SHARE = 0.7
MIN_TYPE = 5
MIN_TEST = 10
LUCK_SHUFFLES = 1000
TYPES = ("trending, calm", "trending, volatile", "choppy, calm", "choppy, volatile")


def market_type(ret_7d: float, vol_24h: float, vol_median: float) -> str:
    trend = "trending" if abs(ret_7d) >= TREND_PCT else "choppy"
    vol = "volatile" if vol_24h >= vol_median else "calm"
    return f"{trend}, {vol}"


@dataclass
class TypeStats:
    market: str
    trades: int
    lost: int

    @property
    def loss_rate(self) -> float | None:
        return None if self.trades == 0 else self.lost / self.trades


@dataclass
class StrategyRegime:
    strategy: str
    train: int
    test: int
    vol_median: float | None
    by_type: list[TypeStats]
    model_brier: float | None
    baseline_brier: float | None
    usable: bool
    rates: dict[str, float] = field(default_factory=dict)
    base_rate: float | None = None
    _train: tuple = ()
    _test: tuple = ()


def _fit(types: list[str], lost: np.ndarray) -> tuple[dict[str, float], float]:
    base = float(lost.mean())
    rates = {}
    for t in TYPES:
        m = np.array([x == t for x in types])
        if m.sum() >= MIN_TYPE:
            rates[t] = (lost[m].sum() + 1) / (m.sum() + 2)
    return rates, base


def _predict(types: list[str], rates: dict[str, float], base: float) -> np.ndarray:
    return np.array([rates.get(t, base) for t in types])


def strategy_regime(name: str, trades: list) -> StrategyRegime | None:
    known = [t for t in trades if t.vol_24h is not None and t.ret_7d is not None]
    if len(known) < MIN_TYPE * 2 + MIN_TEST:
        return None
    cut = int(len(known) * TRAIN_SHARE)
    train, test = known[:cut], known[cut:]
    vol_median = float(np.median([t.vol_24h for t in train]))
    tr_types = [market_type(t.ret_7d, t.vol_24h, vol_median) for t in train]
    te_types = [market_type(t.ret_7d, t.vol_24h, vol_median) for t in test]
    tr_lost = np.array([t.roi_pct < 0 for t in train], float)
    te_lost = np.array([t.roi_pct < 0 for t in test], float)
    rates, base = _fit(tr_types, tr_lost)
    pred = _predict(te_types, rates, base)
    mb = float(np.mean((pred - te_lost) ** 2))
    bb = float(np.mean((base - te_lost) ** 2))
    all_types = tr_types + te_types
    all_lost = np.concatenate([tr_lost, te_lost])
    by_type = [TypeStats(t, int(sum(x == t for x in all_types)),
                         int(sum(l for x, l in zip(all_types, all_lost) if x == t))) for t in TYPES]
    return StrategyRegime(name, len(train), len(test), vol_median, by_type, round(mb, 4), round(bb, 4),
                          usable=len(test) >= MIN_TEST and mb < bb, rates=rates, base_rate=base,
                          _train=(tr_types, tr_lost), _test=(te_types, te_lost))


def pooled(results: list[StrategyRegime]) -> tuple[float, float]:
    errs, base = [], []
    for r in results:
        types, lost = r._test
        errs += list((_predict(types, r.rates, r.base_rate) - lost) ** 2)
        base += list((r.base_rate - lost) ** 2)
    return float(np.mean(errs)), float(np.mean(base))


def luck_test(results: list[StrategyRegime], shuffles: int = LUCK_SHUFFLES, seed: int = 0) -> float | None:
    if not results:
        return None
    real, _ = pooled(results)
    rng = np.random.default_rng(seed)
    at_least = 0
    for _ in range(shuffles):
        errs = []
        for r in results:
            tr_types, tr_lost = r._train
            rates, base = _fit(list(rng.permutation(tr_types)), tr_lost)
            te_types, te_lost = r._test
            errs += list((_predict(te_types, rates, base) - te_lost) ** 2)
        at_least += float(np.mean(errs)) <= real
    return round((at_least + 1) / (shuffles + 1), 4)
