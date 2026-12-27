"""Read-only Windows status probe. Never query chat items, titles or credentials."""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import time
from contextlib import closing
from dataclasses import dataclass


@dataclass(frozen=True)
class Snapshot:
    state: str
    active: int
    waiting: tuple[str, ...]
    coverage: str
    outcome: str | None = None  # Local animation hint, excluded from public telemetry.

    def public(self):
        return dict(state=self.state, active=self.active if self.coverage != "offline" else None,
                    waiting=len(self.waiting) if self.coverage == "events" else None,
                    coverage=self.coverage)


def thread_url(thread):
    if not re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", thread):
        raise ValueError("Invalid local thread ID")
    return "codex://threads/" + thread


class Monitor:
    """Full feed requires an initial snapshot and ordered events from the same host."""
    def __init__(self):
        self.tasks = {}
        self.pending = {}
        self.status_wait = set()
        self.uncertain = set()
        # Keep retired IDs until the feed resets so delayed events cannot affect a new turn.
        self.ended_turns = set()
        self.connected = False
        self.full = False
        self.outcome = None

    def reset(self, tasks=None, *, full=False):
        self.__init__()
        self.connected = tasks is not None
        self.full = full and self.connected
        self.tasks = dict(tasks or {})

    def poll(self, path, since):
        terminal = {}
        tasks = active_turns(path, since, terminal)
        prior = self.tasks
        self.reset(tasks)
        if prior and not tasks:
            results = {terminal.get(item) for item in prior.items()}
            if "failed" in results:
                self.outcome = "failed"
            elif results == {"completed"}:
                self.outcome = "completed"

    def end(self, thread, *, retire=True):
        turn = self.tasks.pop(thread, None)
        if retire and turn is not None:
            self.ended_turns.add((thread, turn))
        self.pending.pop(thread, None)
        self.status_wait.discard(thread)
        self.uncertain.discard(thread)

    def event(self, msg):
        if not self.connected or not self.full:
            return
        self.outcome = None
        method = msg["method"]
        p = msg.get("params", {})
        t = p.get("threadId")
        if not t:
            return
        if method == "turn/started":
            turn = p["turn"]["id"]
            if (t, turn) in self.ended_turns:
                return
            if t in self.tasks and self.tasks[t] is None:
                self.tasks[t] = turn
            elif self.tasks.get(t) != turn:
                self.end(t)
                self.tasks[t] = turn
        elif method == "turn/completed":
            turn = p["turn"]["id"]
            if (t, turn) in self.ended_turns:
                return
            self.ended_turns.add((t, turn))
            if t in self.tasks and self.tasks[t] in (None, turn):
                self.end(t)
                status = p["turn"].get("status")
                if not self.tasks and status in ("completed", "failed"):
                    self.outcome = status
        elif method == "thread/status/changed":
            status = p["status"]
            if status["type"] == "idle":
                self.end(t)
            elif status["type"] == "active":
                self.tasks.setdefault(t, None)
                self.uncertain.discard(t)
                flags = set(status.get("activeFlags", []))
                if flags & {"waitingOnApproval", "waitingOnUserInput"}:
                    self.status_wait.add(t)
                else:
                    self.status_wait.discard(t)
            elif t in self.tasks:
                self.end(t, retire=False)
                self.uncertain.add(t)
        elif method == "serverRequest/resolved":
            self.pending.get(t, set()).discard(p["requestId"])
        elif method in {"item/commandExecution/requestApproval",
                        "item/fileChange/requestApproval", "item/permissions/requestApproval",
                        "item/tool/requestUserInput", "mcpServer/elicitation/request"}:
            if t not in self.tasks:
                return
            turn = p.get("turnId", self.tasks[t])
            if (t, turn) in self.ended_turns:
                return
            if self.tasks[t] is None:
                self.tasks[t] = turn
            if turn == self.tasks[t]:
                self.pending.setdefault(t, set()).add(msg["id"])

    def snapshot(self):
        waiting = tuple(sorted(self.status_wait | {t for t, ids in self.pending.items() if ids}))
        if waiting:
            state = "interaction"
        elif not self.connected or self.uncertain:
            state = "unknown"
        else:
            state = "working" if self.tasks else "idle"
        coverage = "offline" if not self.connected else ("events" if self.full else "turns_only")
        return Snapshot(state, len(self.tasks), waiting, coverage, self.outcome if state == "idle" else None)

    def open_waiting(self, thread):
        if thread not in self.snapshot().waiting:
            return False
        os.startfile(thread_url(thread))
        return True


def _archived_threads(path, candidates):
    # A cancelled turn can remain inProgress if its history write failed.
    # Only explicit archive flags override history. Missing metadata is common
    # for new threads, and a busy state database must not hide live work.
    if not candidates:
        return set()
    try:
        uri = path.with_name("state_5.sqlite").resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=0.1)) as db:
            db.execute("PRAGMA query_only=ON")
            params = ",".join("?" for _ in candidates)
            rows = db.execute(f"SELECT id FROM threads WHERE id IN ({params}) AND archived=1",
                              tuple(candidates))
            return {thread for thread, in rows}
    except (OSError, sqlite3.Error):
        return set()


def active_turns(path, since, terminal=None):
    # Internal projection, not a public API. A previous process may have crashed
    # leaving orphan rows. Only consider the newest turn of each thread.
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True,
                                 timeout=0.25)) as db:
        db.execute("PRAGMA query_only=ON")
        rows = db.execute("""
            SELECT thread_id, turn_id, status, started_at FROM thread_turns AS a
            WHERE (started_at >= ? OR (started_at IS NULL AND status='inProgress'))
            AND NOT EXISTS (SELECT 1 FROM thread_turns AS b
                WHERE b.thread_id=a.thread_id AND b.rollout_ordinal>a.rollout_ordinal)
        """, (since,))
        tasks = {}
        uncertain = False
        for thread, turn, status, started in rows:
            if status in ("completed", "failed", "interrupted"):
                if terminal is not None:
                    terminal[thread, turn] = status
                continue
            if status != "inProgress" or started is None or not thread or not turn:
                uncertain = True
                continue
            tasks[thread] = turn
    for thread in _archived_threads(path, tasks):
        tasks.pop(thread)
    # A partial row in one conversation must not hide confirmed work
    # elsewhere. Never report idle based on an incomplete projection.
    if uncertain and not tasks:
        raise ValueError("Unrecognized turn metadata")
    return tasks


class DesktopHostMissing(ValueError):
    """The process query succeeded but found no matching desktop host."""


class DesktopHostConflict(ValueError):
    """More than one desktop client in this Windows session owns a server."""


def desktop_host():
    # Other clients can launch the same packaged app-server. Only trust an
    # owner from the desktop app directory, and never export command lines.
    script = r"""
    $ErrorActionPreference='Stop'
    $session = [Diagnostics.Process]::GetCurrentProcess().SessionId
    Get-CimInstance Win32_Process -Filter "Name='codex.exe'" |
      Where-Object { $_.SessionId -eq $session -and
                     $_.ExecutablePath -like '*\OpenAI.Codex_*\app\resources\codex.exe' -and
                     $_.CommandLine -match '\bapp-server\b' } |
      ForEach-Object {
        $parent = Get-Process -Id $_.ParentProcessId -ErrorAction SilentlyContinue
        if ($parent -and $parent.ProcessName -in 'ChatGPT','Codex') {
          $app = [IO.Path]::GetDirectoryName([IO.Path]::GetDirectoryName($_.ExecutablePath))
          if ($parent.Path -and [IO.Path]::GetDirectoryName($parent.Path) -eq $app -and
              $parent.StartTime -le $_.CreationDate) {
            $s=([DateTimeOffset]$_.CreationDate).ToUnixTimeSeconds()
            Write-Output "$($_.ProcessId) $s"
          }
        }
      }
    """
    data = subprocess.check_output(["powershell.exe", "-NoProfile", "-NonInteractive",
                                    "-Command", script], timeout=6,
                                   creationflags=subprocess.CREATE_NO_WINDOW,
                                   stdin=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL)
    if not data.strip():
        raise DesktopHostMissing()
    if len(data.strip().splitlines()) > 1:
        raise DesktopHostConflict()
    pid, since = map(int, data.split())
    return pid, since


class ProcessHandle:
    def __init__(self, pid, since):
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),)*4
        kernel.GetProcessTimes.restype = wintypes.BOOL
        kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        kernel.CloseHandle.restype = wintypes.BOOL
        self.kernel = kernel
        # SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION
        self.handle = kernel.OpenProcess(0x100000 | 0x1000, False, pid)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            created, exited, cpu_kernel, cpu_user = (wintypes.FILETIME() for _ in range(4))
            if not kernel.GetProcessTimes(self.handle, ctypes.byref(created), ctypes.byref(exited),
                                          ctypes.byref(cpu_kernel), ctypes.byref(cpu_user)):
                raise ctypes.WinError(ctypes.get_last_error())
            ticks = (created.dwHighDateTime << 32) | created.dwLowDateTime
            if (ticks - 116444736000000000)//10000000 != since or not self.alive():
                raise OSError("Desktop host changed during discovery")
        except BaseException:
            self.close()
            raise

    def alive(self):
        result = self.kernel.WaitForSingleObject(self.handle, 0)
        if result == 0x102:  # WAIT_TIMEOUT: process is still running.
            return True
        if result == 0:  # WAIT_OBJECT_0: process has exited.
            return False
        raise ctypes.WinError(ctypes.get_last_error())

    def close(self):
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None


def watch(path, seconds, host=desktop_host, *, open_process=None,
          on_snapshot=None, stop_event=None):
    # Existing injected hosts can supply synthetic PIDs; tests can inject their own handle.
    if open_process is None and host is desktop_host:
        open_process = ProcessHandle
    monitor = Monitor()
    deadline = time.monotonic()+seconds
    previous = None
    host_info = None
    process = None
    next_discovery = next_query = 0
    discovery_delay = query_delay = 1
    try:
        while True:
            if stop_event is not None and stop_event.is_set():
                return monitor.snapshot()
            if process is not None:
                try:
                    alive = process.alive()
                except OSError:
                    alive = False
                if not alive:
                    process.close()
                    process = host_info = None
                    monitor.reset()
                    next_discovery = next_query = 0
                    query_delay = 1

            if host_info is None and time.monotonic() >= next_discovery:
                try:
                    pid, since = host()
                    if open_process is not None:
                        process = open_process(pid, since)
                    host_info = (pid, since)
                    discovery_delay = 1
                except (OSError, subprocess.SubprocessError, ValueError):
                    monitor.reset()
                    next_discovery = time.monotonic()+discovery_delay
                    discovery_delay = min(discovery_delay*2, 30)

            if host_info is not None and time.monotonic() >= next_query:
                try:
                    monitor.poll(path, host_info[1])
                    query_delay = 1
                except (OSError, sqlite3.Error, ValueError):
                    monitor.reset()
                    next_query = time.monotonic()+query_delay
                    query_delay = min(query_delay*2, 30)

            current = monitor.snapshot()
            if current != previous:
                if on_snapshot is None:
                    print(json.dumps(current.public()), flush=True)
                else:
                    on_snapshot(current)
                previous = current
            if time.monotonic() >= deadline:
                return current
            if stop_event is None:
                time.sleep(1)
            else:
                stop_event.wait(1)
    finally:
        if process is not None:
            process.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=int, default=0, choices=range(0, 3601),
                        metavar="0..3600")
    args = parser.parse_args()
    home = Path(os.environ.get("CODEX_HOME") or Path.home()/".codex")
    result = watch(home/"thread_history_1.sqlite", args.seconds)
    raise SystemExit(2 if result.state == "unknown" else 0)
