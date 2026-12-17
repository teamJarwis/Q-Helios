from dataclasses import dataclass


@dataclass
class RuleCheck:
    status: str
    value: float | None
    loss_with_stop_pct: float | None
    message: str
    slider_pct: float | None = None


def check(
    *, rule_name: str, metric: str, threshold: float, action: str, stop_loss_pct: float | None,
    strategy_name: str, scenario_name: str,
    has_enough_data: bool, loss_pct: float | None, near_miss_count: int,
) -> RuleCheck:
    where = f"{strategy_name} on {scenario_name}"
    if metric == "loss_pct":
        if not has_enough_data or loss_pct is None:
            return RuleCheck("no_number", None, None,
                             f"Your rule '{rule_name}' wasn't checked for {where}: the crash test has no number "
                             f"there (not enough data).")
        value = loss_pct
        fired = value <= -threshold
        if value < 0:
            seen = f"the crash test says it would lose about {abs(value):.0f}%"
        else:
            seen = f"the crash test says it would gain about {value:.0f}%"
        limit = f"your limit is a {threshold:g}% loss"
    else:
        value = float(near_miss_count)
        fired = value >= threshold
        times = "time" if near_miss_count == 1 else "times"
        seen = f"the market moved this far {near_miss_count} {times} while it was out"
        limit = f"your limit is {threshold:g}"

    if not fired:
        return RuleCheck("ok", value, None, f"Your rule '{rule_name}' didn't fire for {where}: {seen}; {limit}.")

    text = f"Your rule '{rule_name}' fired for {where}: {seen}; {limit}."
    with_stop = None
    if action == "stop_loss" and stop_loss_pct is not None:
        text += (f" Your rule says to use a {stop_loss_pct:g}% stop-loss: set the stop-loss slider of your "
                 f"{strategy_name} subscription in Delta to {stop_loss_pct:g}% (Q-Helios doesn't change it for you).")
        if metric == "loss_pct":
            with_stop = max(value, -stop_loss_pct)
            text += (f" With it, this crash test would lose about {abs(with_stop):.0f}% instead; a very fast"
                     f" move can jump past a stop, so the real loss can be a bit bigger.")
    slider = stop_loss_pct if action == "stop_loss" and stop_loss_pct is not None else None
    return RuleCheck("triggered", value, with_stop, text, slider)
