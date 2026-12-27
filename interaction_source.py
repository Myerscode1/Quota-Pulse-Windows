"""Read only request identifiers from the desktop's local turn projection."""
from contextlib import closing
from dataclasses import dataclass
import os
from pathlib import Path
import sqlite3
import subprocess

from pulse_runtime import active_turns, desktop_host, ProcessHandle, thread_url
from uia_attention import ApprovalProbe, focus_desktop


@dataclass(frozen=True)
class Question:
    thread: str
    turn: str
    item: str
    asynchronous: bool


@dataclass(frozen=True)
class Attention:
    pending: bool | None
    threads: tuple[str, ...] = ()
    approval: bool | None = None
    questions: tuple[Question, ...] = ()

    def dismissible(self):
        # A retained approval also takes priority when its control tree is unavailable.
        if self.pending and self.threads and self.approval is not True and self.questions:
            first = self.questions[0]
            if first.thread == self.threads[0] and first.asynchronous:
                return first
        return None

    def without(self, ignored):
        if not ignored or not self.threads or self.approval is True or not self.questions:
            return self
        remaining = tuple(q for q in self.questions if q not in ignored)
        threads = tuple(dict.fromkeys(q.thread for q in remaining))
        return Attention(bool(remaining), threads, self.approval, remaining)


class ApprovalState:
    """Retain an uncertain approval only for its original host and candidate turns."""

    def __init__(self):
        self.host = None
        self.candidates = set()

    def update(self, host, tasks, detected) -> bool:
        if self.host != host:
            self.host = host
            self.candidates.clear()
        current = set(tasks.items())
        if detected is True:
            self.candidates = current
        elif detected is False:
            self.candidates.clear()
        else:
            self.candidates.intersection_update(current)
        return bool(self.candidates)


def history_path():
    return Path(os.environ.get('CODEX_HOME') or Path.home()/'.codex')/'thread_history_1.sqlite'


def current_question_threads():
    path = history_path()
    _, since = desktop_host()
    tasks = active_turns(path, since)
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True, timeout=0.3)) as db:
        return {thread for thread, _ in pending_questions(db, tasks)}


def open_attention(details):
    """Open only a currently pending thread. Approval controls lack a thread ID."""
    if details.pending is not True:
        return False
    try:
        if details.approval is True or not details.threads:
            return focus_desktop()
        current = current_question_threads()
        for thread in details.threads:
            if thread in current:
                os.startfile(thread_url(thread))
                # Dispatching a protocol URL can leave the existing window minimized.
                return focus_desktop()
    except (OSError, ValueError, sqlite3.Error, subprocess.SubprocessError):
        return False
    return False


def pending_questions(db, tasks):
    return {(q.thread, q.item) for q in question_records(db, tasks)}


def question_records(db, tasks):
    if not tasks:
        return ()
    # Keep user text in SQLite. An unanswered question in an active turn
    # stays pending regardless of age. Closing the UI may leave no event.
    sql = """
        WITH replies AS (
            SELECT r.rollout_ordinal, json_extract(part.value,'$.text') AS body
            FROM thread_items r, json_each(CASE WHEN json_valid(r.item_json)
                 THEN r.item_json END, '$.content') AS part
            WHERE r.thread_id=?1 AND r.turn_id=?2 AND r.item_type='userMessage'
              AND part.type='object'
        ), envelopes AS (
            SELECT rollout_ordinal,
                   substr(body, length(?3)+1, instr(body,?4)-length(?3)-1) AS payload
            FROM replies WHERE instr(body,?3)=1 AND instr(body,?4)>length(?3)
        ), answers AS (
            SELECT rollout_ordinal, json_extract(entry.value,'$.questionItemId') AS ref
            FROM envelopes, json_each(CASE WHEN json_valid(payload) THEN payload END) entry
            WHERE entry.type='object'
        )
        SELECT q.item_id, json_extract(q.item_json,'$.delivery')
        FROM thread_items q
        WHERE q.thread_id=?1 AND q.turn_id=?2 AND q.item_type='agentMessage'
          AND q.item_id GLOB 'call_?*' AND CASE WHEN json_valid(q.item_json)
              THEN json_array_length(q.item_json, '$.questions')>0 END
          AND NOT EXISTS (
              SELECT 1 FROM answers a WHERE a.rollout_ordinal>q.rollout_ordinal
                AND CASE WHEN json_valid(a.ref) THEN
                    json_extract(a.ref,'$[0]')='request_user_input_async'
                    AND json_extract(a.ref,'$[1]')=q.item_id END
          )
        ORDER BY q.rollout_ordinal, q.item_id
    """
    tags = ('<send_user_message_question_reply>', '</send_user_message_question_reply>')
    # Use the same stable thread order as clicking the question mark.
    return tuple(Question(thread, turn, item, delivery == "async")
                 for thread, turn in sorted(tasks.items())
                 for item, delivery in db.execute(sql, (thread, turn, *tags)))


def watch_interactions(stop_event, on_change, on_details=None):
    path = history_path()
    last = None

    def publish(details):
        nonlocal last
        if last == details:
            return
        if last is None or last.pending is not details.pending:
            on_change(details.pending)
        if on_details is not None:
            on_details(details)
        last = details

    approval_state = ApprovalState()
    while not stop_event.is_set():
        exited = False
        try:
            pid, since = desktop_host()
            with closing(ProcessHandle(pid, since)) as host, closing(ApprovalProbe()) as probe, closing(
                sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True, timeout=0.3)
            ) as db:
                db.execute('PRAGMA query_only=ON')
                while not stop_event.is_set():
                    if not host.alive():
                        # Unknown snapshots retain the last question in the UI.
                        # A confirmed host exit retires those requests instead.
                        exited = True
                        break
                    version = db.execute("PRAGMA data_version").fetchone()
                    tasks = active_turns(path, since)
                    approval = probe.sample() if tasks else False
                    if stop_event.is_set():
                        return
                    if tasks and not host.alive():
                        exited = True
                        break
                    # UIA can take seconds. Don't attach a delayed observation
                    # to a replacement turn or replay an already answered request.
                    current = tasks
                    if tasks and db.execute("PRAGMA data_version").fetchone() != version:
                        current = active_turns(path, since)
                    candidates = dict(tasks.items() & current.items()) if approval is True else current
                    if not candidates:
                        approval = None if current else False
                    questions = question_records(db, current)
                    threads = tuple(dict.fromkeys(q.thread for q in questions))
                    approval_seen = approval_state.update((pid, since), candidates, approval)
                    # A missing control tree cannot confirm that an approval ended.
                    # An answered question, however, has its own explicit resolution.
                    pending = bool(threads) or approval_seen
                    publish(Attention(pending, () if approval_seen else threads, approval, questions))
                    stop_event.wait(0.8)
        except (OSError, ValueError, sqlite3.Error, subprocess.SubprocessError):
            pass
        if not stop_event.is_set():
            publish(Attention(False if exited else None))
        stop_event.wait(2)
