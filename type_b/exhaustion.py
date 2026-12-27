"""Chronological, non-overlapping 30-minute quota warning checks."""
from collections import Counter
from dataclasses import dataclass
from math import isfinite

from type_b import forecast

HORIZON = 1800


@dataclass(frozen=True)
class Result:
    hits: int = 0
    misses: int = 0
    false_alarms: int = 0
    correct_negatives: int = 0
    no_prediction: int = 0
    natural_resets: int = 0
    suspected_manual_resets: int = 0
    gaps: int = 0
    unfinished: int = 0


def _break(previous, current):
    t, remaining, deadline = previous
    u, value, next_deadline = current
    if not 0 < u-t <= forecast.MAX_AGE:
        return "gaps"
    if u >= deadline:
        return "natural_resets"
    if not forecast.same_deadline(deadline, next_deadline):
        # An unspent window can slide forward until the first debit.
        if forecast.rolling_deadline(previous,current):
            return None
        return "suspected_manual_resets"
    if value > remaining:
        return "gaps"  # An inconsistent reading is not proof of a manual reset.
    return None


def evaluate(points, *, model="baseline"):
    """Consume one ordered history of (time, (remaining, deadline)).

    Start each run with five minutes of warmup. Predictions are frozen at
    the origin. A positive label needs an observed zero before reset, a
    negative one needs a positive reading at or past the horizon.
    """
    counts = Counter()
    history = []
    previous = target = warning = None
    for stamp, (value, deadline) in points:
        if not (all(type(n) in (int,float) and isfinite(n) for n in (stamp,value,deadline))
                and 0 <= value <= 100 and deadline > stamp):
            if history:
                counts["gaps"] += 1
            history.clear()
            previous = target = None
            continue
        point = stamp, value, deadline
        reason = _break(previous,point) if previous else None
        if reason:
            if history:
                counts[reason] += 1
            history.clear()
            target = None
        previous = point
        if value == 0:
            # Clear the whole run so repeated zero samples cannot count again.
            if history:
                if target is not None and stamp > target:
                    counts["gaps"] += 1  # First zero straddles the cutoff.
                elif target is None or warning is None:
                    counts["no_prediction"] += 1
                else:
                    counts["hits" if warning else "misses"] += 1
            history.clear()
            target = None
            continue
        history.append((stamp,(value,deadline)))
        if target is not None and stamp >= target:
            if warning is None:
                counts["no_prediction"] += 1
            else:
                counts["false_alarms" if warning else "correct_negatives"] += 1
            target = None
        if target is None and stamp-history[0][0] >= 300:
            history = [p for p in history if p[0] >= stamp-forecast.LOOKBACK]
            estimate = forecast.projection(history,stamp,reset=deadline,model=model)
            target = stamp+HORIZON
            warning = None if estimate.speed is None else (
                estimate.exhaustion is not None and estimate.exhaustion <= target
                and estimate.exhaustion < deadline)
    if history:
        counts["unfinished"] += 1
    return Result(**counts)
