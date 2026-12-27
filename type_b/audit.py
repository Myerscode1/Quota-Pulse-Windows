"""Read-only local forecast review. Run with python -m type_b.audit."""
from dataclasses import asdict
import json

from type_b import account, backtest, data, exhaustion, forecast, samples


def review(points):
    active = 0
    used = False
    previous = None
    for stamp, (value, deadline) in points:
        point = stamp, value, deadline
        if previous:
            if previous[2] and previous[0] < previous[2] <= stamp:
                used = False
            if (not used and stamp - previous[0] <= forecast.MAX_AGE
                    and forecast.comparable(previous, point) and value < previous[1]):
                active += 1
                used = True
        previous = point
    return {
        "samples": len(points),
        "cycles_with_observed_drops": active,
        "paired_30m": asdict(backtest.evaluate(points)),
        # Fixed model for the entire replay: choosing today's winner on past
        # events would let future results influence earlier alerts.
        "baseline_exhaustion_30m": asdict(exhaustion.evaluate(points)),
    }


def main():
    scope = account.current_scope()
    if not scope:
        raise SystemExit("No current account")
    history = samples.history(data.load_history)
    summary = {key: review(history[cycle]) for cycle, key in samples.WINDOWS.items()}
    if scope != account.current_scope():
        raise SystemExit("Account changed during review")
    print(json.dumps(summary, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
