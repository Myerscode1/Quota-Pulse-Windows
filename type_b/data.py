"""Blocking data adapters for the Type B manager's worker thread."""

from contextlib import closing
from datetime import datetime
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
import math
from pathlib import Path, PureWindowsPath
import sqlite3
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import interaction_source
import pulse_runtime
from type_b import account

_loader = SourceFileLoader("_quota_meter", str(ROOT / "quota" / "CodexMeter.pyw"))
_meter = module_from_spec(spec_from_loader(_loader.name, _loader))
_loader.exec_module(_meter)


def _number(value):
    if type(value) in (int, float) and math.isfinite(value):
        return value
    return None


def _quota(snapshot, observed, source, error, scope=None):
    result = dict(five_hour=None, weekly=None, five_hour_reset=None, weekly_reset=None,
                  observed=observed.timestamp() if observed else None,
                  credits=None, expires=[], source=source, error=error, scope=scope)
    count = snapshot.get("reset_count")
    plan = snapshot.get("plan_type")
    result["plan_type"] = plan.strip().casefold() if isinstance(plan,str) else None
    # The CLI reports this Pro tier as "prolite". Normalize for display only;
    # account partitioning still uses the original login identity and plan.
    if result["plan_type"] == "prolite":
        result["plan_type"] = "pro"
    if type(count) is int and count >= 0:
        result["credits"] = count
    dates = snapshot.get("reset_expiries")
    if isinstance(dates, list):
        result["expires"] = sorted(n for n in dates if _number(n) is not None)
    result["weekly_unlimited"] = result["weekly_present"] = snapshot.get("weekly_unlimited") is True
    for window in (snapshot.get("primary"), snapshot.get("secondary")):
        if not isinstance(window, dict):
            continue
        field = {300: "five_hour", 10080: "weekly"}.get(window.get("window_minutes"))
        if field == "weekly":
            result["weekly_present"] = True
            result["weekly_unlimited"] = window.get("unlimited") is True
            if result["weekly_unlimited"]:
                continue
        if field:
            used = _number(window.get("used_percent"))
            result[field] = None if used is None else max(0, min(100, 100 - used))
            reset = _number(window.get("resets_at"))
            if reset and reset <= time.time():
                result[field] = None
            else:
                result[field + "_reset"] = reset
    return result


def load_quota(live=False):
    """Return results only for the login that started the request."""
    state = account.login_state()
    scope = state[0]
    if not scope:
        return _quota({}, None, "none", True)
    if live:
        try:
            windows, count, dates, plan = _meter.read_live_limits(include_unlimited=True, include_plan=True)
            snapshot = dict(reset_count=count, reset_expiries=dates, plan_type=plan)
            for field, (duration, item) in zip(("primary", "secondary"), windows.items()):
                if duration == 10080 and item.get("unlimited") is True:
                    snapshot["weekly_unlimited"] = True
                    continue
                snapshot[field] = dict(window_minutes=duration, used_percent=item.get("usedPercent"),
                                       resets_at=item.get("resetsAt"))
            now = datetime.now().astimezone()
            if account.login_state() != state:
                return _quota({}, None, "none", True)
            # The service owns the atomic cache. Never update legacy quota.json.
            return _quota(snapshot, now, "live", False, scope)
        except Exception:
            # The legacy CLI adapter can fail at process, transport or schema level.
            pass
    try:
        snapshot, observed, cached = _meter.current_snapshot()
        if account.login_state() != state:
            return _quota({}, None, "none", True)
        if account.snapshot_scope(snapshot) == scope:
            return _quota(snapshot, observed, "cache" if cached else "local", bool(live), scope)
    except Exception:
        pass
    return _quota({}, None, "none", True, scope if account.login_state() == state else None)


def load_history():
    """Merge only log points with an explicit account binding."""
    state = account.login_state()
    empty = {300: [], 10080: []}
    if not state[0]:
        return empty
    points = {300: {}, 10080: {}}
    end = time.time()
    try:
        for limits, observed in _meter.quota_records():
            stamp = observed.timestamp()
            if not end - 7*86400 <= stamp <= end or account.snapshot_scope(limits) != state[0]:
                continue
            for window in (limits.get("primary"), limits.get("secondary")):
                if not isinstance(window, dict) or window.get("unlimited") is True:
                    continue
                cycle = window.get("window_minutes")
                used = _number(window.get("used_percent"))
                reset = _number(window.get("resets_at"))
                if cycle in points and used is not None and 0 <= used <= 100 and reset and reset > stamp:
                    points[cycle][stamp] = (100-used, reset)
    except (OSError, TypeError, ValueError, AttributeError):
        pass
    if account.login_state() != state:
        return empty
    return {cycle: sorted(rows.items()) for cycle,rows in points.items()}


def _read_only(path):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.3)


_host_identity = None
_host_refresh = 0


def _open_host():
    global _host_identity, _host_refresh
    if _host_identity and time.monotonic() < _host_refresh:
        try:
            return _host_identity[1], pulse_runtime.ProcessHandle(*_host_identity)
        except OSError:
            pass
    _host_identity = None
    identity = pulse_runtime.desktop_host()
    handle = pulse_runtime.ProcessHandle(*identity)
    _host_identity = identity
    _host_refresh = time.monotonic() + 20
    return identity[1], handle


def _running(path, db, model_column):
    since, handle = _open_host()
    with closing(handle) as host:
        active = pulse_runtime.active_turns(path, since)
        try:
            waiting = {thread for thread, _ in interaction_source.pending_questions(db, active)}
        except sqlite3.Error:
            waiting = set()
        rows = db.execute(f"""
            SELECT thread_id, turn_id, started_at, {model_column} FROM thread_turns
            WHERE status='inProgress' AND started_at >= ?
            ORDER BY started_at DESC, rollout_ordinal DESC
        """, (since,))
        tasks = [(thread, dict(id=turn, started=started, model=model,
                               status="interaction" if thread in waiting else "working"))
                 for thread, turn, started, model in rows if active.get(thread) == turn]
        return (True, tasks) if host.alive() else (False, [])


def _thread_details(path, records):
    if not records:
        return
    try:
        with closing(_read_only(path.with_name("state_5.sqlite"))) as state:
            columns = {row[1] for row in state.execute("PRAGMA table_info(threads)")}
            fields = ", ".join(name if name in columns else "NULL"
                               for name in ("title", "cwd", "model"))
            query = f"SELECT {fields} FROM threads WHERE id=?"
            details = {}
            for thread, task in records:
                if thread not in details:
                    details[thread] = state.execute(query, (thread,)).fetchone()
                if details[thread]:
                    title, cwd, model = details[thread]
                    title = " ".join((title or "").split())
                    task["title"] = title if len(title) <= 48 else title[:47] + "…"
                    task["project"] = PureWindowsPath(cwd or "").name
                    task["model"] = task.get("model") or model
    except sqlite3.Error:
        pass


def load_tasks():
    state, records = task_snapshot()
    return state == "online", records


def task_snapshot():
    """Read turn metadata only. A dead or replaced host cannot own active turns."""
    path = interaction_source.history_path()
    try:
        if not path.exists():
            return "no_history", []
        with closing(_read_only(path)) as db:
            db.execute("BEGIN")
            columns = {row[1] for row in db.execute("PRAGMA table_info(thread_turns)")}
            if not {"thread_id","turn_id","started_at","status","rollout_ordinal"} <= columns:
                return "schema", []
            model_column = "model" if "model" in columns else "NULL"
            ordering = ("COALESCE(completed_at, started_at)" if "completed_at" in columns
                        else "started_at")
            finished = "completed_at" if "completed_at" in columns else "NULL"
            duration = "duration_ms" if "duration_ms" in columns else "NULL"
            ended = [(thread, dict(id=turn, started=started, finished=end, duration_ms=ms,
                                   status=status, model=model))
                     for thread, turn, started, status, model, end, ms in db.execute(f"""
                         SELECT thread_id, turn_id, started_at, status, {model_column}, {finished}, {duration}
                         FROM thread_turns WHERE status IN ('completed','failed','interrupted')
                         ORDER BY {ordering} DESC, rollout_ordinal DESC LIMIT 10
                     """)]
            active = []
            try:
                connected, active = _running(path, db, model_column)
                state = "online" if connected else "unconfirmed"
            except pulse_runtime.DesktopHostMissing:
                state = "no_host"
            except pulse_runtime.DesktopHostConflict:
                state = "host_conflict"
            except subprocess.TimeoutExpired:
                state = "timeout"
            except PermissionError:
                state = "denied"
            except subprocess.SubprocessError:
                state = "probe_failed"
            except sqlite3.Error:
                state = "history"
            except (OSError, ValueError):
                state = "unconfirmed"
        records = sorted(active, key=lambda pair: pair[1]["status"] != "interaction") + ended
        for thread, task in records:
            task["thread_id"] = thread
        _thread_details(path, records)
        return state, [task for _, task in records]
    except PermissionError:
        return "denied", []
    except (OSError, sqlite3.Error):
        return "history", []
