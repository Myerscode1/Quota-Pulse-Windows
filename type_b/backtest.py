"""Paired, chronological holdouts for one quota history."""
from bisect import bisect_left
from collections import deque
from dataclasses import dataclass
from functools import lru_cache
from math import isfinite

from type_b import forecast


HORIZON = 30 * 60
TOLERANCE = 2 * 60
MAX_PAIRS = 48
MAX_ATTEMPTS = 96
MAX_POINTS = 16384
RETENTION = 7 * 86400


@dataclass(frozen=True)
class Result:
    count: int = 0
    baseline_mae: float | None = None
    robust_mae: float | None = None
    model: str = "baseline"
    unchanged_mae: float | None = None


def _cycles(points, start=0):
    """Split only at a passed deadline, not a few seconds of reset jitter."""
    deadline = None
    for i in range(start, len(points)):
        stamp, (_, reset) = points[i]
        if reset and reset > stamp:
            if deadline and stamp >= deadline and not forecast.same_deadline(deadline, reset):
                yield start, i
                start = i
            deadline = reset
    if start < len(points):
        yield start, len(points)


def evaluate(points):
    """Score only observed outcomes near 30 minutes, never interpolated labels."""
    if not points:
        return Result()
    start = bisect_left(points, points[-1][0]-RETENTION, key=lambda p: p[0])
    if len(points)-start <= MAX_POINTS:
        return _evaluate(tuple(points[start:]))
    # Reserve raw history too: a dense current week can otherwise evict every
    # earlier observation before the paired-window budget is even applied.
    ranges = sorted(_cycles(points, start), key=lambda span: span[1]-span[0])
    budget = MAX_POINTS
    tails = []
    for index, (lo, hi) in enumerate(ranges):
        keep = min(hi-lo, budget//(len(ranges)-index))
        tails.append((hi-keep, hi))
        budget -= keep
    return _evaluate(tuple(p for lo, hi in sorted(tails) for p in points[lo:hi]))


@lru_cache(maxsize=4)
def _evaluate(points):
    if len(points) < 4:
        return Result()
    times = [p[0] for p in points]
    if any(not isfinite(t) for t in times) or any(a >= b for a, b in zip(times, times[1:])):
        return Result()

    # Mark discontinuities once. The marks are used only to validate the
    # outcome, never to filter or smooth the history sent to either model.
    runs = [0]
    for (t, (v, d)), (u, (w, e)) in zip(points, points[1:]):
        broken = (u-t > forecast.MAX_AGE or not forecast.comparable((t, v, d), (u, w, e)))
        runs.append(runs[-1] + broken)

    # Round-robin attempts, not just successes: even a dense, unscorable
    # cycle cannot consume every opportunity to sample the preceding cycle.
    active = deque(_holdouts(points,times,runs,lo,hi) for lo,hi in reversed(list(_cycles(points))))
    errors = [0.0, 0.0, 0.0]
    newest_origin = earliest_reset = None
    count = attempts = 0
    while active and count < MAX_PAIRS and attempts < MAX_ATTEMPTS:
        cycle = active.popleft()
        try:
            pair = next(cycle)
        except StopIteration:
            continue
        active.append(cycle)
        attempts += 1
        if pair is None:
            continue
        now, reset, pair_errors = pair
        for n, error in enumerate(pair_errors):
            errors[n] += error
        count += 1
        newest_origin = now if newest_origin is None else max(newest_origin,now)
        earliest_reset = reset if earliest_reset is None else min(earliest_reset,reset)

    if not count:
        return Result()
    baseline, robust, unchanged = (error/count for error in errors)
    use_robust = (count >= 8 and earliest_reset <= newest_origin and
                  baseline - robust >= max(.25, baseline * .1))
    return Result(count, baseline, robust, "robust" if use_robust else "baseline", unchanged)


def _holdouts(points, times, runs, lo, hi):
    latest = times[hi-1]
    for i in range(hi-2, lo+1, -1):
        now, (left, reset) = points[i]
        target = now + HORIZON
        if not reset or target >= reset or target-TOLERANCE > latest:
            continue
        k = bisect_left(times, target, i+1, hi)
        j = min((k-1, min(k, hi-1)), key=lambda n: abs(times[n]-target))
        end, (actual, deadline) = points[j]
        if (abs(end-target) > TOLERANCE or end > latest or runs[i] != runs[j]
                or end >= reset or not forecast.same_deadline(reset, deadline)):
            continue

        prefix = points[bisect_left(times, now-forecast.LOOKBACK, lo, i):i+1]
        rates = [forecast.rate(prefix, now, reset=reset, model=m) for m in ("baseline","robust")]
        if any(r is None or not isfinite(r) or r < 0 for r in rates):
            # Don't spend all attempts in a dense segment with no usable model.
            latest = end - 300
            yield None
            continue
        # Score the unchanged-quota reference on the exact same held-out observations.
        yield now, reset, [abs(max(0, left-speed*(end-now)) - actual) for speed in (*rates,0)]
        latest = now  # no overlapping outcome windows
