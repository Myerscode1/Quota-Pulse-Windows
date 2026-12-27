"""Estimates from a contiguous tail of measured quota samples."""
from dataclasses import dataclass
import math

MAX_GAP = 3600
LOOKBACK = 3 * 3600
MAX_AGE = 15 * 60


def same_deadline(a, b):
    if a is None or b is None:
        return a is b
    return abs(a - b) <= 3


def rolling_deadline(previous, current):
    """At full quota the estimated window end can advance until first use."""
    t, value, end = previous
    u, after, next_end = current
    if (value != 100 or after is None or not end or not next_end
            or not t < u < end or not 0 < next_end-end <= u-t+30):
        return False
    return any(abs(end-t-duration) <= 30 and
               t-30 <= next_end-duration <= u+30
               for duration in (5*3600, 7*86400))


def comparable(previous, current):
    a, before, deadline = previous
    b, after, next_deadline = current
    return (0 < b - a <= MAX_GAP and (same_deadline(deadline, next_deadline)
            or rolling_deadline(previous, current))
            and deadline is not None and b < min(deadline, next_deadline)
            and before is not None and after is not None
            and 0 <= after <= before <= 100)


def stable_readings(points):
    """Ignore brief, confirmed out-of-order reports from concurrent sessions.

    Keep a rise if the new reading persists, the deadline changes, or it is
    still unconfirmed at the end. In those cases the rate must restart.
    """
    result = []
    pending = []
    for point in points:
        if result:
            stamp, low, deadline = result[-1]
            t, value, reset = point
            if (low is not None and value is not None and 0 < t-stamp <= 120
                    and deadline and t < deadline and same_deadline(deadline,reset)):
                if value > low:
                    pending.append(point)
                    continue
                pending.clear()
        result.extend(pending)
        pending.clear()
        result.append(point)
    return result + pending


def _robust(points):
    """Use observed five-minute blocks, allowing irregular sample intervals.

    Cap a single burst at the second highest block rate. Flat blocks still
    count toward elapsed time; a full idle quarter-hour retires the old rate.
    """
    end = points[-1]
    blocks = []
    for point in reversed(points[:-1]):
        seconds = end[0] - point[0]
        if seconds < 300:
            continue
        blocks.append(((point[1]-end[1])/seconds, seconds))
        end = point
    active = sorted(speed for speed, _ in blocks if speed > 0)
    if not active:
        return 0.0
    if len(active) < 2:
        return None
    ceiling = active[-2]
    return sum(min(speed,ceiling)*span for speed,span in blocks)/sum(span for _,span in blocks)


@dataclass(frozen=True)
class Projection:
    speed: float | None
    exhaustion: float | None
    _message: tuple[str, str]

    def text(self, tr):
        return tr(*self._message)


def _number(value):
    return type(value) in (int,float) and math.isfinite(value)


def projection(points, now, *, reset=None, model="baseline"):
    """Project exhaustion at a constant pace, even beyond the next reset."""

    if model not in ("baseline","robust"):
        raise ValueError(f"Unknown rate model: {model}")
    insufficient = Projection(None, None, ('样本不足', 'Too few samples'))
    if not _number(now) or (reset is not None and (not _number(reset) or reset <= now)):
        return insufficient
    readings = []
    for stamp, (value, deadline) in points:
        if not _number(stamp):
            readings.clear()
        elif now - LOOKBACK <= stamp <= now:
            if not _number(value) or not 0 <= value <= 100 or not _number(deadline):
                readings.clear()
            else:
                readings.append((stamp, value, deadline))
    recent = stable_readings(readings)
    if not recent:
        return insufficient
    latest, remaining, deadline = recent[-1]
    if now - latest > MAX_AGE:
        return Projection(None, None, ('采样已过期', 'Stale sample'))
    if not deadline or deadline <= now or (reset is not None and not same_deadline(deadline, reset)):
        return Projection(None, None, ('等待新周期采样', 'Awaiting cycle sample'))
    if remaining == 0:
        return Projection(None, None, ('额度已用尽', 'Quota exhausted'))
    start = len(recent) - 1
    drops = 0
    while start and comparable(recent[start - 1], recent[start]):
        # Long pauses (including sleep) are not observed idle time. Apply the
        # same discontinuity rule to both inputs and backtest outcomes.
        if recent[start][0] - recent[start-1][0] > MAX_AGE:
            break
        if model == "robust":
            if latest - recent[start][0] >= 1800 or (latest - recent[start][0] >= 900 and not drops):
                break
        if latest - recent[start][0] >= 1800 and drops >= 2:
            break
        drops += recent[start - 1][1] > recent[start][1]
        start -= 1
    first, initial, _ = recent[start]
    span = latest - first
    if len(recent) - start < 3 or span < 300:
        return insufficient
    if not drops:
        return Projection(0.0, None, ('近期未观察到消耗', 'No recent usage'))
    if drops < 2:
        return insufficient
    speed = (initial-remaining)/span if model == "baseline" else _robust(recent[start:])
    if not speed:
        return insufficient
    exhaustion = latest + remaining / speed
    if not math.isfinite(exhaustion):
        return insufficient

    def result(zh, en):
        return Projection(speed, exhaustion, (zh, en))

    if exhaustion >= deadline:
        return result('按近期速度可用至重置', 'Likely lasts until reset')
    if exhaustion <= now:
        return result('等待最新采样', 'Awaiting fresh sample')
    minutes = math.ceil((exhaustion - now) / 60)
    if minutes >= 120:
        hours, mins = divmod(minutes, 60)
        return result(f'按近期速度约剩 {hours} 小时 {mins} 分', f'~{hours}h {mins}m at recent pace')
    return result(f'按近期速度约剩 {minutes} 分', f'~{minutes} min at recent pace')

def rate(points, now, *, reset=None, model="baseline"):
    """Percentage points per second, zero for flat samples, None if unavailable."""
    return projection(points, now, reset=reset, model=model).speed


def forecast_text(points, now, tr, *, reset=None, model="baseline"):
    return projection(points, now, reset=reset, model=model).text(tr)
