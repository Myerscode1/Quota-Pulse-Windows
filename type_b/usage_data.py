"""Account-scoped aggregates for the analytics tab. No transcript content leaves SQLite."""
from contextlib import closing
from datetime import date, datetime, timedelta
import os
from pathlib import Path
import sqlite3
import time

from type_b import account, budget, data, prefs, quick, quota_service


def daily(reply):
    counts = {}
    for row in reply.get("dailyUsageBuckets") or []:
        d, n = row.get("startDate"), row.get("tokens")
        if (type(n) is not int or n < 0 or not isinstance(d, str) or
                date.fromisoformat(d).isoformat() != d or d in counts):
            raise ValueError("Invalid daily usage")
        counts[d] = n
    return counts or None


def activity(home, owner, now):
    if not all(owner):
        return None
    start = now.date() - timedelta(days=6)
    begin = datetime.combine(start, datetime.min.time())
    def connect(name):
        return sqlite3.connect((home/name).resolve().as_uri()+"?mode=ro", uri=True, timeout=.5)
    with closing(connect("state_5.sqlite")) as state:
        threads = {r[0] for r in state.execute("""
            SELECT id FROM threads WHERE creator_account_id=? AND creator_user_id=?
            AND coalesce(model,'')!='codex-auto-review'
            AND coalesce(thread_source,'')!='guardian_review'""", owner)}
    if not threads:
        return None
    totals = {k: [0]*168 for k in ("messages", "plugins", "tools")}
    seen = set()
    with closing(connect("thread_history_1.sqlite")) as history:
        rows = history.execute("""
            SELECT thread_id, item_id, item_type, created_at_ms,
                CASE WHEN item_type='mcpToolCall'
                THEN json_extract(item_json,'$.pluginId') IS NOT NULL
                     AND json_extract(item_json,'$.pluginId')!='' ELSE 0 END
            FROM thread_items WHERE created_at_ms BETWEEN ? AND ?
                AND item_type IN ('userMessage','mcpToolCall') ORDER BY created_at_ms
        """, (int(begin.timestamp()*1000), int(now.timestamp()*1000)))
        for thread, uid, kind, stamp, tagged in rows:
            if thread not in threads or (uid and (kind, uid) in seen):
                continue
            if uid:
                seen.add((kind, uid))
            at = datetime.fromtimestamp(stamp/1000)
            i = (at.date()-start).days*24 + at.hour
            totals["messages" if kind == "userMessage" else "tools"][i] += 1
            if tagged:
                totals["plugins"][i] += 1
    return totals


SOURCES = ("tokens", "hoursLocal")
CACHE_TTL = 600


def _valid(source, value):
    if not isinstance(value, dict) or not value:
        return False
    def count(n):
        return type(n) is int and 0 <= n < 2**53
    if source == "tokens":
        return all(isinstance(k, str) and date.fromisoformat(k).isoformat() == k and count(v)
                   for k, v in value.items())
    return (set(value) == {"messages", "plugins", "tools"} and
            all(isinstance(row,list) and len(row) == 168 and all(map(count,row))
                for row in value.values()))


def cached(scope, now):
    """Read only same-day aggregates from the current account and plan."""
    result = {}
    if not scope or account.current_scope() != scope:
        return result
    for source in SOURCES:
        item = quota_service._read(f"usage-{source}.json")
        try:
            if (item.get("scope") == scope and item.get("day") == budget.local_day(now)
                    and type(item.get("at")) in (float,int) and 0 <= now-item["at"] < CACHE_TTL
                    and _valid(source, item.get("value"))):
                result[source] = item
        except (ValueError, OverflowError):
            continue
    return result


def collect(scope, source):
    state = account.login_state()
    if not scope or scope != state[0]:
        return None
    started = time.time()
    if source == "tokens":
        value = daily(data._meter.read_usage())
        at = time.time()
    elif source == "hoursLocal":
        home = Path(os.environ.get("CODEX_HOME") or Path.home()/".codex")
        at = started
        value = activity(home, account.login_state(owner=True), datetime.fromtimestamp(at))
    else:
        raise ValueError("Unknown usage source")
    day = budget.local_day(started)
    if (not _valid(source, value) or state != account.login_state()
            or day != budget.local_day(time.time())):
        return None
    item = dict(scope=scope, day=day, at=at, value=value)
    try:
        quota_service._write(f"usage-{source}.json", item)
    except OSError:
        pass  # The panel can still use the fresh result.
    return item


def layout(status, now):
    def valid(k):
        return budget.percent(status.get(k)) and (status.get(k+"_reset") or 0) > now
    week = valid("weekly") and not status.get("weekly_unlimited")
    short = valid("five_hour")
    return ("dual" if week else "short") if short else ("week" if week else "none")


def snapshot(app, now, stats, loading=(), cached_sources=()):
    status = app.data
    mode = layout(status, now)
    weekly, short = mode in ("week","dual"), mode in ("short","dual")
    live = (status.get("source") == "live" and not status.get("error") and
            0 <= now-(status.get("observed") or 0) <= 120)
    options = app.prefs
    plan = budget.daily(status, options, now) if weekly else None
    estimate = ""
    if live and mode != "none":
        estimate = quick.estimate(app, "weekly" if weekly else "five_hour", now)
    def clock(t, pattern="%m/%d %H:%M"):
        return datetime.fromtimestamp(t).strftime(pattern) if t else ""
    def period(k):
        return dict(value=status[k], reset=clock(status[k+"_reset"]), cycle=status[k+"_reset"])
    label = status.get("plan_type") or ""
    stats = stats or {}
    def source_state(key):
        item = stats.get(key)
        if item:
            return dict(at=clock(item["at"]), cached=key in cached_sources)
        return dict(loading=key in loading)
    return dict(time=clock(now, "%Y-%m-%dT%H:%M:%S"), plan=label[:32], live=live,
                observed=clock(status.get("observed")), mode=mode, quiet=options["quiet"],
                weekly=period("weekly") if weekly else None, short=period("five_hour") if short else None,
                unlimited=quick.unlimited(app,"weekly"), estimate=estimate,
                day=clock(now, "%Y-%m-%d"), shortLimit=budget.short_limit(options),
                weekEnabled=options["daily_notice"], shortEnabled=options["short_notice"],
                budget=dict(opening=plan.opening, amount=plan.amount, manual=plan.manual,
                            target=plan.target, days=plan.days) if plan else None,
                sources={key:source_state(key) for key in SOURCES},
                tokens=stats.get("tokens",{}).get("value"),
                hoursLocal=stats.get("hoursLocal",{}).get("value"))


def commit(scope, msg):
    """Recheck identity, day and reset before making a setting effective."""
    status = quota_service.read_status() or {}
    now = time.time()
    if (not scope or status.get("scope") != scope or status.get("source") != "live"
            or status.get("error") or not 0 <= now-(status.get("observed") or 0) <= 120
            or msg.get("day") != budget.local_day(now)):
        return False
    options = prefs.read()
    period = msg.get("period")
    value = msg.get("target")
    if "enabled" in msg:
        if "target" in msg or type(msg["enabled"]) is not bool:
            return False
        mode = layout(status, now)
        if period == "week" and mode in ("week","dual") and msg.get("cycle")==status.get("weekly_reset"):
            changes = dict(daily_notice=msg["enabled"])
        elif period == "short" and mode in ("short","dual") and msg.get("cycle")==status.get("five_hour_reset"):
            changes = dict(short_notice=msg["enabled"])
        else:
            return False
    elif "target" not in msg:
        return False
    elif period == "week" and layout(status, now) in ("dual","week"):
        plan = budget.daily(status, options, now)
        if not plan or msg.get("cycle") != status.get("weekly_reset"):
            return False
        if value is not None and (not budget.percent(value) or round(value,1) != value
                                  or value > round(plan.opening-.1,1)):
            return False
        amount = None if value is None else round(plan.opening-value,1)
        changes = dict(daily_amounts=budget.overrides(options, plan, amount))
    elif period == "short" and layout(status, now) in ("dual","short"):
        if msg.get("cycle") != status.get("five_hour_reset") or type(value) is not int or not 1 <= value <= 100:
            return False
        changes = dict(short_limit=value)
    else:
        return False
    if account.current_scope() != scope:
        return False
    prefs.save(**changes)
    return True
