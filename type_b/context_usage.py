"""Local, per-thread window estimates. Never use the cumulative tokens_used column."""
from contextlib import closing
from datetime import datetime
import json
import os
from pathlib import Path
import sqlite3
import threading
import time
import tomllib

from type_b import account

LIMITS = (20000, 10000, 30000, 0)
TAIL = 512 * 1024


def tokens(value):
    return str(value) if value < 1000 else f"{value/1000:.1f}".removesuffix(".0")+"K"


def details(row, en=False):
    """Window capacity and early compaction are deliberately separate."""
    used, capacity = row["used"], row["capacity"]
    usage = f"{tokens(used)} / {tokens(capacity)}"
    remaining = tokens(capacity-used)
    margin = tokens(row["margin"])
    if en:
        return (f"Used {usage} · {remaining} left",
                f"~{margin} to compaction" if row["margin"] else "At estimated threshold")
    return (f"已用 {usage} · 余 {remaining}",
            f"距预计压缩约 {margin}" if row["margin"] else "已达预计压缩点")


def limit(options):
    value = options.get("context_lead")
    return value if type(value) is int and value in LIMITS else LIMITS[0]


def compact_at(capacity, config):
    # Default Codex reports 95% of the raw window and compacts at 90%.
    # https://github.com/openai/codex/blob/main/codex-rs/protocol/src/openai_models.rs
    point = capacity*90//95
    override = config.get("model_auto_compact_token_limit")
    if type(override) is int and override > 0:
        point = min(point, override)
    after = config.get("model_post_turn_compact_threshold_percent")
    if type(after) is int and 0 < after <= 100:
        point = min(point, capacity*after//100)
    return point


def ranked(readings, options):
    lead = limit(options) or LIMITS[0]
    return {key:dict(row, near=row["margin"]<=lead)
            for key,row in sorted(readings.items(), key=lambda pair:(pair[1]["margin"],-pair[1]["at"]))}


def config_for(home):
    try:
        data = tomllib.loads((home/"config.toml").read_text(encoding="utf-8-sig"))
        profile = data.get("profiles",{}).get(data.get("profile"),{})
        return {**data, **profile}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def last_sample(path):
    # A rollout can be gigabytes long. Only parse usage events, never messages.
    with path.open("rb") as stream:
        start = max(0, stream.seek(0, 2)-TAIL)
        stream.seek(start)
        rows = stream.read(TAIL).split(b"\n")
    for raw in reversed(rows[bool(start):]):
        head = raw[:200]
        if b'"type":"compacted"' in head or b'"type":"context_compacted"' in head:
            return None
        if b'"type":"token_count"' not in head:
            continue
        try:
            event = json.loads(raw)
            payload = event["payload"]
            if event["type"] != "event_msg" or payload["type"] != "token_count":
                continue
            info = payload["info"]
            if not info:
                continue
            used = info["last_token_usage"]["total_tokens"]
            capacity = info["model_context_window"]
            stamp = datetime.fromisoformat(event["timestamp"]).timestamp()
            if type(used) is int and type(capacity) is int and 0 < used <= capacity < 2**53:
                return stamp, used, capacity
            return None
        except (KeyError, TypeError, ValueError, OverflowError, OSError):
            continue
    return None


class Reader:
    def __init__(self):
        self.cache = {}

    def read(self):
        home = Path(os.environ.get("CODEX_HOME") or Path.home()/".codex")
        owner = account.login_state(owner=True)
        if not all(owner):
            self.cache.clear()
            return {}
        try:
            uri = (home/"state_5.sqlite").resolve().as_uri()+"?mode=ro"
            with closing(sqlite3.connect(uri, uri=True, timeout=.25)) as db:
                candidates = db.execute("""
                    SELECT id, rollout_path, substr(title,1,80), updated_at FROM threads
                    WHERE creator_account_id=? AND creator_user_id=? AND archived=0
                    AND coalesce(thread_source,'user') IN ('user','agent_created_thread')
                    AND coalesce(model,'')!='codex-auto-review'
                    ORDER BY updated_at DESC
                """, owner)
                rows = []
                recent = time.time()-300
                for thread, path, title, stamp in candidates:
                    if len(rows)>=12 and (not isinstance(stamp,(int,float)) or stamp<recent):
                        break
                    rows.append((thread,path,title))
            sessions = (home/"sessions").resolve()
        except (OSError, sqlite3.Error):
            return {}
        result, cache = {}, {}
        config = config_for(home)
        for thread, filename, title in rows:
            try:
                path = Path(filename.removeprefix("\\\\?\\")).resolve()
                if not path.is_relative_to(sessions) or not path.name.endswith(f"-{thread}.jsonl"):
                    continue
                stat = path.stat()
                key = (path, stat.st_mtime_ns, stat.st_size)
                sample = self.cache[key] if key in self.cache else last_sample(path)
                cache[key] = sample
                if sample:
                    stamp, used, capacity = sample
                    point = compact_at(capacity,config)
                    result[thread] = dict(title=" ".join((title or "").split())[:60],
                                          point=point, margin=max(0,point-used),
                                          at=stamp, used=used, capacity=capacity,
                                          left=round(100*(capacity-used)/capacity))
            except (OSError, ValueError, TypeError, RuntimeError, AttributeError):
                continue
        self.cache = cache
        return result if account.login_state(owner=True) == owner else {}


class Alerts:
    def __init__(self):
        self.started = time.time()
        self.low = set()
        self.seen = {}

    def check(self, readings, options):
        threshold = limit(options)
        alerts = []
        for thread, row in readings.items():
            stamp = row["at"]
            if stamp <= self.seen.get(thread, 0):
                continue
            self.seen[thread] = stamp
            if row["margin"] > threshold+3000:
                self.low.discard(thread)
            if (threshold and row["margin"] <= threshold and thread not in self.low
                    and stamp >= self.started and not options.get("focus")):
                self.low.add(thread)
                alerts.append((thread, row))
        if len(self.seen)>128:
            self.seen = {k:self.seen[k] for k in readings}
            self.low.intersection_update(self.seen)
        return alerts


def watch(stop, updates):
    reader = Reader()
    def run():
        while not stop.is_set():
            updates.put(reader.read())
            if stop.wait(8):
                break
    threading.Thread(target=run, name="context-usage", daemon=True).start()
