from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
import subprocess
import sys
from unittest.mock import Mock, patch

from type_b import data, tasks


class ArchivedTaskTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "thread_history_1.sqlite"
        self.state = self.path.with_name("state_5.sqlite")
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript("""
                CREATE TABLE thread_turns(thread_id, turn_id, started_at, completed_at, status, rollout_ordinal);
                INSERT INTO thread_turns VALUES ('a','past',1,61,'completed',1),
                                                ('a','stale',100,NULL,'inProgress',2);
                CREATE TABLE thread_items(thread_id, turn_id, item_id, item_type, item_json, rollout_ordinal);
                INSERT INTO thread_items VALUES ('a','stale','call_old','agentMessage','{"questions":[{}]}',3);
            """)
        self.monitor = data.pulse_runtime.Monitor()

    def snapshot(self):
        self.monitor.poll(self.path, 10)
        with patch.object(data.interaction_source, "history_path", return_value=self.path), \
             patch.object(data, "_open_host", return_value=(10, Mock(**{"alive.return_value": True}))):
            status, rows = data.task_snapshot()
        self.assertEqual(status, "online")
        live = {r["thread_id"]: r["id"] for r in rows if r["status"] in ("working", "interaction")}
        self.assertEqual(live, self.monitor.tasks)
        self.assertEqual(len(live), self.monitor.snapshot().active)
        return rows

    def test_archive_alone_retires_timer_and_question_without_completion_cue(self):
        with closing(sqlite3.connect(self.state)) as db:
            db.executescript("CREATE TABLE threads(id PRIMARY KEY, archived); INSERT INTO threads VALUES ('a',0);")
            self.assertEqual(self.snapshot()[0]["status"], "interaction")
            db.execute("UPDATE threads SET archived=1")
            db.commit()
        rows = self.snapshot()
        self.assertEqual([r["id"] for r in rows], ["past"])
        self.assertEqual(tasks.elapsed(rows[0], 90000), "1:00")
        self.assertEqual(self.monitor.snapshot().state, "idle")
        self.assertIsNone(self.monitor.snapshot().outcome)

    def test_archived_turn_does_not_mask_parallel_work_or_pending_input(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript("""
                INSERT INTO thread_turns VALUES ('b','long',100,NULL,'inProgress',1),
                                                ('c','wait',200,NULL,'inProgress',1),
                                                ('d','unknown',300,NULL,'inProgress',1);
                INSERT INTO thread_items VALUES ('c','wait','call_new','agentMessage','{"questions":[{}]}',2);
            """)
        with closing(sqlite3.connect(self.state)) as db:
            db.executescript("""
                CREATE TABLE threads(id PRIMARY KEY, archived);
                INSERT INTO threads VALUES ('a',1), ('b',0), ('c',0);
            """)
        rows = self.snapshot()
        self.assertEqual([(r["id"], r["status"]) for r in rows],
                         [("wait", "interaction"), ("unknown", "working"),
                          ("long", "working"), ("past", "completed")])
        self.assertEqual(tasks.elapsed(rows[2], 18100), "5:00:00")
        self.assertEqual(self.monitor.snapshot().state, "working")
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(data.interaction_source.pending_questions(db, self.monitor.tasks),
                             {("c", "call_new")})

    def test_unavailable_archive_metadata_does_not_hide_work(self):
        self.assertEqual(self.snapshot()[0]["id"], "stale")
        self.assertFalse(self.state.exists())
        with closing(sqlite3.connect(self.state)) as db:
            db.execute("CREATE TABLE threads(id PRIMARY KEY)")
            self.assertEqual(self.snapshot()[0]["id"], "stale")
            db.execute("BEGIN EXCLUSIVE")
            self.assertEqual(self.snapshot()[0]["id"], "stale")


class TaskTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32", "Windows desktop discovery")
    def test_same_codex_binary_started_by_two_clients(self):
        # Run the production filter over synthetic CIM rows, including a
        # second client starting the very same packaged app-server binary.
        run = subprocess.check_output
        fixture = r"""
        function Get-CimInstance {
            $s = [Diagnostics.Process]::GetCurrentProcess().SessionId
            foreach ($n in $candidates) {
                [pscustomobject]@{
                    SessionId=$s; ProcessId=$n; ParentProcessId=($n+10)
                    ExecutablePath='C:\Apps\OpenAI.Codex_1\app\resources\codex.exe'
                    CommandLine='codex.exe app-server'
                    CreationDate=[DateTimeOffset]::FromUnixTimeSeconds(100+$n).LocalDateTime
                }
            }
        }
        function Get-Process {
            param($Id)
            $name = if ($Id -eq 12) { 'Skydive' } else { 'ChatGPT' }
            $dir = if ($Id -eq 12) { 'C:\Tools' } else { 'C:\Apps\OpenAI.Codex_1\app' }
            [pscustomobject]@{ProcessName=$name;Path="$dir\$name.exe";StartTime=[datetime]'1970-01-01T00:00:00Z'}
        }
        """
        def probe(candidates):
            def simulated(args, **kwargs):
                script = "$candidates=@(" + candidates + ")\n" + fixture + args[-1]
                return run([*args[:-1], script], **kwargs)
            with patch.object(subprocess, "check_output", simulated):
                return data.pulse_runtime.desktop_host()
        self.assertEqual(probe("2,1"), (1,101))
        self.assertEqual(probe("1,2"), (1,101))
        with self.assertRaises(data.pulse_runtime.DesktopHostMissing):
            probe("2")
        with self.assertRaises(data.pulse_runtime.DesktopHostConflict):
            probe("1,3")

    def test_monitor_diagnosis_preserves_history_and_allows_recovery(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.db"
            with patch.object(data.interaction_source, "history_path", return_value=path):
                self.assertEqual(data.task_snapshot(), ("no_history", []))
                with closing(sqlite3.connect(path)) as db:
                    self.assertEqual(data.task_snapshot()[0], "schema")
                    db.execute("CREATE TABLE thread_turns(thread_id, turn_id, started_at, status, rollout_ordinal)")
                    db.execute("INSERT INTO thread_turns VALUES ('t','old',1,'completed',1)")
                    db.commit()
                for exc, state in [
                    (data.pulse_runtime.DesktopHostMissing(), "no_host"),
                    (data.pulse_runtime.DesktopHostConflict(), "host_conflict"),
                    (subprocess.TimeoutExpired("probe", 6), "timeout"),
                    (subprocess.CalledProcessError(1, "probe"), "probe_failed"),
                    (PermissionError(), "denied"),
                    (sqlite3.OperationalError("database is locked"), "history"),
                    (ValueError(), "unconfirmed"),
                ]:
                    with patch.object(data, "_running", side_effect=exc):
                        status, rows = data.task_snapshot()
                        self.assertEqual(status, state)
                        self.assertEqual(rows[0]["status"], "completed")
                with patch.object(data, "_running", return_value=(True, [])):
                    self.assertEqual(data.task_snapshot()[0], "online")

    def test_no_desktop_does_not_mask_ambiguous_host(self):
        with patch.object(subprocess, "check_output", side_effect=[b"", b"1 2\n3 4\n"]):
            with self.assertRaises(data.pulse_runtime.DesktopHostMissing):
                data.pulse_runtime.desktop_host()
            with self.assertRaises(ValueError) as ex:
                data.pulse_runtime.desktop_host()
            self.assertNotIsInstance(ex.exception, data.pulse_runtime.DesktopHostMissing)

    def test_duration_sources(self):
        self.assertEqual(tasks.elapsed(dict(status="working", started=100), 3761), "1:01:01")
        self.assertEqual(tasks.elapsed(dict(status="failed", started=100, finished=172), 999), "1:12")
        self.assertEqual(tasks.elapsed(dict(status="failed", duration_ms=2300), 999), "0:02")
        self.assertEqual(tasks.elapsed(dict(status="completed", started=100), 999), "—")

    def test_history_available_without_host(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.db"
            with closing(sqlite3.connect(path)) as db:
                db.execute("CREATE TABLE thread_turns(thread_id, turn_id, started_at, completed_at, status, rollout_ordinal)")
                db.execute("INSERT INTO thread_turns VALUES ('thread', 'turn', 11, 24, 'completed', 0)")
                db.commit()
            with closing(sqlite3.connect(path.with_name("state_5.sqlite"))) as db:
                db.execute("CREATE TABLE threads(id, title, cwd, model)")
                db.execute("INSERT INTO threads VALUES ('thread', ?, ?, 'test')",
                           ("Test\n" * 24, r"C:\sample\demo"))
                db.commit()
            with patch.object(data.interaction_source, "history_path", return_value=path), \
                 patch.object(data, "_running", side_effect=OSError):
                connected, (task,) = data.load_tasks()
            self.assertFalse(connected)
            self.assertEqual(task["project"], "demo")
            self.assertEqual(task["model"], "test")
            self.assertEqual(len(task["title"]), 48)
            self.assertNotIn("\n", task["title"])
            self.assertEqual(tasks.elapsed(task, 100), "0:13")
