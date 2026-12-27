"""Daily budget from the first local observation of a weekly window."""
from dataclasses import dataclass
from datetime import datetime
from math import ceil, isfinite


def local_day(stamp):
    return datetime.fromtimestamp(stamp).date().isoformat()


def percent(value):
    return type(value) in (int, float) and 0 <= value <= 100


@dataclass(frozen=True)
class Budget:
    key: str
    opening: float
    days: int
    amount: float
    manual: bool

    @property
    def target(self):
        return round(self.opening-self.amount, 4)


def daily(status, options, now):
    opening = status.get("budget_start")
    reset = status.get("weekly_reset")
    scope = status.get("scope")
    if (not scope or not percent(status.get("weekly")) or status.get("weekly_unlimited")
            or not isinstance(opening, (tuple, list)) or len(opening) != 3):
        return None
    stamp, initial, cycle = opening
    if (not percent(initial) or not initial or reset != cycle
            or type(reset) not in (int, float) or not isfinite(reset)
            or type(stamp) not in (int, float) or not 0 < stamp <= now < reset
            or local_day(stamp) != local_day(now)):
        return None
    # Count the last partial day once. Later reads never move today's marker.
    days = min(7, max(1, ceil((reset-stamp)/86400)))
    key = f"{local_day(stamp)}:{scope}:{int(reset)}"
    choice = options.get("daily_amounts", {}).get(key)
    manual = percent(choice) and 0 < choice <= initial
    amount = choice if manual else min(initial, max(.1, round(initial/days, 1)))
    return Budget(key, initial, days, amount, manual)


def overrides(options, budget, amount):
    today = budget.key.split(":", 1)[0]+":"
    values = {k:v for k,v in options.get("daily_amounts", {}).items() if k.startswith(today)}
    if amount is None:
        values.pop(budget.key, None)
    else:
        values[budget.key] = min(budget.opening, max(.1, round(amount,1)))
    return values


def short_limit(options):
    value = options.get("short_limit",20)
    return value if type(value) is int and 1 <= value <= 100 else 20


def marker(status, options, now, key):
    if not percent(status.get(key)) or (key == "weekly" and status.get("weekly_unlimited")):
        return None
    if key == "weekly" and options.get("daily_notice", True):
        plan = daily(status, options, now)
        if plan:
            return plan.target/100
    # The inner hand, and the outer hand without a budget, follow elapsed time.
    end = status.get(key+"_reset")
    if not end or end <= now:
        return None
    length = 604800 if key == "weekly" else 18000
    return round(max(0, 1-(end-now)/length),4)


def fresh(status, now):
    observed = status.get("observed")
    return (bool(status.get("scope")) and not status.get("error")
            and status.get("source") == "live" and type(observed) in (float, int)
            and observed > 0 and 0 <= now-observed <= 120)


def critical(status, now):
    return any(percent(status.get(key)) and status[key] <= 10
               and (status.get(key+"_reset") or 0) > now
               and not (key == "weekly" and status.get("weekly_unlimited"))
               for key in ("weekly", "five_hour"))


def logo_state(status, options, now, active=False):
    """The badge follows the live threshold even after a one-shot cue ends."""
    if (due(status, options, now) or
            (not options.get("quiet") and fresh(status, now) and critical(status, now))):
        return "low"
    return "active" if active else "normal"


def due(status, options, now):
    """Scope and deadline keys only. Never animate cached, missing or reset data."""
    scope = status.get("scope")
    if not fresh(status, now) or options.get("quiet"):
        return {}
    plan = daily(status, options, now)
    reasons = {}
    if (plan and options.get("daily_notice",True)
            and status["weekly"] <= plan.target):
        reasons["day:"+plan.key] = status["weekly_reset"]
    end, left = status.get("five_hour_reset"),status.get("five_hour")
    if (options.get("short_notice",True) and percent(left) and end and end>now
            and left < short_limit(options)):
        reasons[f"short:{scope}:{int(end)}"] = end
    return reasons
