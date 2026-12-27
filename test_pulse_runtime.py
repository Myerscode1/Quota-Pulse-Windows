import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pulse_runtime import Monitor, active_turns, thread_url


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.m = Monitor()
        self.m.reset({"a": "1", "b": "2"}, full=True)

    def event(self, method, thread, **params):
        self.m.event({"method": method, "id": 42,
                      "params": {"threadId": thread, **params}})

    def test_multiple_tasks(self):
        self.event("turn/completed", "a", turn={"id": "1"})
        self.assertEqual(self.m.snapshot().active, 1)
        self.event("turn/completed", "b", turn={"id": "2"})
        self.assertEqual(self.m.snapshot().state, "idle")

    def test_wait_priority_and_resume(self):
        self.event("item/commandExecution/requestApproval", "a", turnId="1")
        self.assertEqual(self.m.snapshot().state, "interaction")
        self.event("serverRequest/resolved", "a", requestId=42)
        self.assertEqual(self.m.snapshot().state, "working")
        self.event("thread/status/changed", "b",
                   status={"type": "active", "activeFlags": ["waitingOnUserInput"]})
        self.assertEqual(self.m.snapshot().waiting, ("b",))
        self.event("thread/status/changed", "b", status={"type": "active"})
        self.assertEqual(self.m.snapshot().waiting, ())

    def test_disconnect(self):
        self.m.reset()
        self.event("turn/started", "a", turn={"id": "1"})
        self.assertEqual(self.m.snapshot().public(),
                         dict(state="unknown", active=None, waiting=None, coverage="offline"))
        self.m.reset({"a": "1"})
        self.assertIsNone(self.m.snapshot().public()["waiting"])

    def test_old_completion_does_not_end_new_turn(self):
        self.event("turn/started", "a", turn={"id": "3"})
        self.event("turn/completed", "a", turn={"id": "1"})
        self.assertEqual(self.m.tasks["a"], "3")

    def test_completion_before_start_cannot_resurrect_turn(self):
        self.event("turn/completed", "a", turn={"id": "1"})
        self.event("turn/started", "a", turn={"id": "3"})
        self.event("turn/started", "a", turn={"id": "1"})
        self.assertEqual(self.m.tasks["a"], "3")
        self.event("item/fileChange/requestApproval", "a", turnId="1")
        self.event("turn/completed", "a", turn={"id": "1"})
        self.assertEqual(self.m.tasks["a"], "3")
        self.assertEqual(self.m.snapshot().waiting, ())

    def test_late_approval_after_completion(self):
        self.event("turn/completed", "a", turn={"id": "1"})
        self.event("item/commandExecution/requestApproval", "a", turnId="1")
        self.assertEqual(self.m.snapshot().waiting, ())
        self.event("turn/started", "a", turn={"id": "3"})
        self.m.event({"method": "item/commandExecution/requestApproval", "id": 43,
                      "params": {"threadId": "a", "turnId": "3"}})
        self.event("item/commandExecution/requestApproval", "a", turnId="1")
        self.event("serverRequest/resolved", "a", requestId=42)
        self.assertEqual(self.m.snapshot().waiting, ("a",))
        self.event("serverRequest/resolved", "a", requestId=43)
        self.assertEqual(self.m.snapshot().waiting, ())
        self.assertEqual(self.m.tasks["a"], "3")

    def test_reconnect_replaces_waiting_state(self):
        self.event("item/tool/requestUserInput", "a", turnId="1")
        self.m.reset()
        self.event("item/tool/requestUserInput", "a", turnId="1")
        self.assertIsNone(self.m.snapshot().public()["waiting"])
        self.m.reset({"a": "3"}, full=True)
        self.event("turn/completed", "a", turn={"id": "1"})
        self.event("item/tool/requestUserInput", "a", turnId="1")
        self.assertEqual(self.m.snapshot().state, "working")
        self.assertEqual(self.m.tasks["a"], "3")

    def test_unknown_coverage_has_no_wait_count(self):
        self.m.reset({"a": "1"}, full=False)
        self.assertIsNone(self.m.snapshot().public()["waiting"])
        self.assertEqual(self.m.snapshot().coverage, "turns_only")

    def test_multiple_requests_resolve_individually(self):
        for request_id in (10, 11):
            self.m.event({"method": "item/commandExecution/requestApproval",
                          "id": request_id, "params": {"threadId": "a", "turnId": "1"}})
        self.event("serverRequest/resolved", "a", requestId=10)
        self.assertEqual(self.m.snapshot().state, "interaction")
        self.event("serverRequest/resolved", "a", requestId=11)
        self.assertEqual(self.m.snapshot().state, "working")

    def test_jump_validation(self):
        ident = "12345678-1234-1234-1234-123456789abc"
        self.m.reset({ident: "1"}, full=True)
        self.assertFalse(self.m.open_waiting(ident))
        self.event("item/tool/requestUserInput", ident, turnId="1")
        with patch("pulse_runtime.os.startfile", create=True) as launch:
            self.assertTrue(self.m.open_waiting(ident))
            launch.assert_called_once_with("codex://threads/" + ident)
        for invalid in ("../x", "https://example.com", ident + "?x"):
            with self.assertRaises(ValueError):
                thread_url(invalid)


class SQLiteTests(unittest.TestCase):
    def test_partial_row_does_not_block_parallel_tasks_or_fake_idle(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"state.sqlite"
            db = sqlite3.connect(path)
            try:
                db.execute("CREATE TABLE thread_turns(thread_id,turn_id,status,started_at,rollout_ordinal)")
                db.execute("INSERT INTO thread_turns VALUES ('incomplete','turn','inProgress',NULL,1)")
                db.commit()
                with self.assertRaises(ValueError):
                    active_turns(path, 10)
                db.executemany("INSERT INTO thread_turns VALUES (?,?,'inProgress',100,1)",
                               [(str(i),str(i)) for i in range(128)])
                db.commit()
                self.assertEqual(len(active_turns(path,10)),128)
            finally:
                db.close()

    def test_stale_and_superseded_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.sqlite"
            db = sqlite3.connect(path)
            try:
                db.execute("CREATE TABLE thread_turns (thread_id, turn_id, status, started_at, rollout_ordinal)")
                db.executemany("INSERT INTO thread_turns VALUES (?, ?, ?, ?, ?)", [
                    ("old", "1", "inProgress", 10, 1),
                    ("done", "2", "inProgress", 100, 1),
                    ("done", "3", "completed", 110, 2),
                    ("live", "4", "inProgress", 120, 1),
                ])
                db.commit()
            finally:
                db.close()
            self.assertEqual(active_turns(path, 50), {"live": "4"})


if __name__ == "__main__":
    unittest.main()
