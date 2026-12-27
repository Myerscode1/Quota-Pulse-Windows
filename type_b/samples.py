"""Seven days of local numeric quota readings, keyed by actual observation time."""
from contextlib import closing
from datetime import datetime
import os
from pathlib import Path
import sqlite3
import time
from type_b import account

WINDOWS = {300: "five_hour", 10080: "weekly"}
RETENTION = 7 * 86400


def path():
    return Path(os.environ["LOCALAPPDATA"]) / "CodexMeter" / "samples.sqlite"


def readings(status):
    stamp = status.get("observed")
    if isinstance(stamp, str):
        stamp = datetime.fromisoformat(stamp).timestamp()
    if not stamp:
        return
    for cycle, key in WINDOWS.items():
        left, deadline = status.get(key), status.get(key+"_reset")
        if left is not None and 0 <= left <= 100 and deadline and deadline > stamp:
            yield cycle, stamp, left, deadline


def record(status):
    scope = status.get("scope")
    if not scope or scope != account.current_scope():
        return
    try:
        rows = list(readings(status))
        if not rows:
            return
        target = path()
        target.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(target, timeout=.25)) as db, db:
            # The old samples table has no owner. Never assign it to the next login.
            db.execute("""CREATE TABLE IF NOT EXISTS scoped_samples(
                scope TEXT, cycle INTEGER, observed REAL, remaining REAL, deadline REAL,
                PRIMARY KEY(scope,cycle,observed)) WITHOUT ROWID""")
            db.executemany("INSERT OR IGNORE INTO scoped_samples VALUES(?,?,?,?,?)",
                           ((scope, *row) for row in rows))
            db.execute("DELETE FROM scoped_samples WHERE observed < ?", (time.time()-RETENTION,))
            for cycle, stamp, _, deadline in rows:
                if cycle == 10080:
                    midnight = datetime.fromtimestamp(stamp).replace(
                        hour=0, minute=0, second=0, microsecond=0).timestamp()
                    return db.execute("""SELECT observed,remaining,deadline FROM scoped_samples
                        WHERE scope=? AND cycle=10080 AND observed BETWEEN ? AND ?
                        AND deadline=? ORDER BY observed LIMIT 1""",
                        (scope, midnight, stamp, deadline)).fetchone()
    except (OSError, KeyError, ValueError, TypeError, sqlite3.Error):
        # A locked or unavailable history must never take down the tray.
        return


def history(load_log):
    scope = account.current_scope()
    if not scope:
        return {cycle: [] for cycle in WINDOWS}
    raw = load_log()
    now = time.time()
    merged = {cycle:dict(raw.get(cycle, [])) for cycle in WINDOWS}
    try:
        with closing(sqlite3.connect(path().as_uri()+"?mode=ro", uri=True, timeout=.25)) as db:
            for cycle, stamp, left, reset in db.execute(
                    """SELECT cycle, observed, remaining, deadline FROM scoped_samples
                       WHERE scope=? AND observed BETWEEN ? AND ?""", (scope,now-RETENTION,now)):
                if cycle in merged:
                    merged[cycle][stamp] = left, reset
    except (OSError, KeyError, ValueError, sqlite3.Error):
        pass
    if account.current_scope() != scope:
        return {cycle: [] for cycle in WINDOWS}
    return {cycle:sorted(points.items()) for cycle,points in merged.items()}


def include_current(history, status):
    if not status.get("scope") or status["scope"] != account.current_scope():
        return
    cutoff = time.time() - RETENTION
    for points in history.values():
        if points and points[0][0] < cutoff:
            points[:] = [p for p in points if p[0] >= cutoff]
    for cycle, stamp, left, deadline in readings(status):
        points = history[cycle]
        if not points or stamp > points[-1][0]:
            points.append((stamp, (left, deadline)))
