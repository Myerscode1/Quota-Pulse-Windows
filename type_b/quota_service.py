"""Single quota producer in the companion process, with atomic local IPC."""
import json
import os
from pathlib import Path
from queue import Empty, Queue
import tempfile
import threading
import time

from type_b import account, data, samples


HOME = Path(os.environ["LOCALAPPDATA"]) / "CodexMeter"
INTERVAL = 60
TTL = 600
POLL = .5
TIMEOUT = 40
_lock = threading.Lock()
_worker = None


def _read(name):
    try:
        value = json.loads((HOME / name).read_bytes())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(name, payload):
    HOME.mkdir(parents=True, exist_ok=True)
    file = tempfile.NamedTemporaryFile(dir=HOME, delete=False)
    path = Path(file.name)
    try:
        with file:
            file.write(json.dumps(payload, allow_nan=False).encode())
        os.replace(path, HOME / name)
    finally:
        path.unlink(missing_ok=True)


def _fresh(status, scope):
    if not scope or not isinstance(status, dict) or status.get("scope") != scope:
        return None
    now = time.time()
    observed = status.get("observed")
    if not isinstance(observed, (float, int)) or not 0 <= now-observed < TTL:
        return None
    result = status.copy()
    if now-observed > 2*INTERVAL and result.get("source") == "live":
        result.update(source="cache", error=True)
    for key in ("five_hour", "weekly"):
        reset = result.get(key+"_reset")
        if reset is not None and (not isinstance(reset, (float,int)) or reset <= now):
            result[key] = result[key+"_reset"] = None
    return result


def read_status():
    """Read an unexpired status for the current account, never a previous login."""
    payload = _read("quota-service.json")
    return _fresh(payload.get("status"), account.current_scope())


def request_refresh():
    """A completed in-flight read also satisfies requests made during that read."""
    ticket = (account.current_scope(), time.time_ns())
    if ticket[0]:
        _write("quota-request.json", dict(scope=ticket[0], requested=ticket[1]))
    return ticket


def refresh_finished(ticket):
    scope, requested = ticket
    if not scope or account.current_scope() != scope or time.time_ns()-requested >= TIMEOUT*10**9:
        return True
    payload = _read("quota-service.json")
    finished = payload.get("finished")
    return payload.get("scope") == scope and isinstance(finished,int) and finished >= requested


def _publish(callback, status, *, scope=None):
    # None is a login boundary. A read failure under the same login must
    # invalidate the numbers without forgetting the user's companion choice.
    if status is None and scope:
        status = {"scope": scope, "error": True}
    if callback:
        try:
            callback(status.copy() if status else None)
        except Exception:
            # IPC consumers cannot prevent the next poll.
            pass


def _refresh(scope, previous):
    try:
        value = _fresh(data.load_quota(live=True), scope)
    except Exception:
        value = None
    if value and value.get("source") == "live":
        return value
    cached = _fresh(previous, scope)
    if cached and (not value or cached["observed"] >= value["observed"]):
        value = dict(cached, source="cache")
    return dict(value, error=True) if value else None


def _query(results, scope, previous, stop_event, cancelled):
    status = _refresh(scope, previous)
    if (status and status.get("source") == "live" and not stop_event.is_set()
            and not cancelled.is_set() and account.current_scope() == scope):
        try:
            opening = samples.record(status)
            if isinstance(opening, tuple):
                status = dict(status, budget_start=list(opening))
        except Exception:
            # Local history is optional; an unavailable DB must not block publication.
            pass
    results.put(status)


def _run(stop_event, on_change):
    scope, current = object(), None
    results = Queue(maxsize=1)
    pending = None
    while not stop_event.is_set():
        active = account.current_scope()
        if active != scope:
            scope = active
            if pending:
                pending.set()
            _publish(on_change, None)
            due = finished = failures = 0
            current = _fresh(_read("quota-service.json").get("status"), scope)
            if current:
                current["source"] = "cache"
                _publish(on_change, current, scope=scope)

        if pending:
            try:
                status = results.get_nowait()
            except Empty:
                pass
            else:
                discard = pending.is_set()
                pending = None
                if discard or account.current_scope() != scope:
                    continue
                current = _fresh(status, scope)
                finished = time.time_ns()
                try:
                    _write("quota-service.json", dict(scope=scope, finished=finished, status=current))
                except OSError:
                    pass
                _publish(on_change, current, scope=scope)
                failures = min(failures+1, 3) if not current or current.get("error") else 0
                due = time.monotonic() + min(300, INTERVAL * 2**failures)
        if scope:
            request = _read("quota-request.json")
            stamp = request.get("requested")
            manual = (request.get("scope") == scope and isinstance(stamp,int)
                      and finished < stamp <= time.time_ns())
            if not pending and (manual or time.monotonic() >= due):
                # Never overlap CLI reads. Keep observing logout and stop while it runs.
                pending = threading.Event()
                threading.Thread(target=_query, args=(results,scope,current,stop_event,pending),
                                 name="quota-read", daemon=True).start()
            if current:
                updated = _fresh(current, scope)
                if updated != current:
                    current = updated
                    _publish(on_change, current, scope=scope)
        stop_event.wait(POLL)


def start(stop_event, on_change=None):
    """Start at most one background worker in the single-instance pet process."""
    global _worker
    with _lock:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_run, args=(stop_event,on_change),
                                       name="quota-service", daemon=True)
            _worker.start()
        return _worker
