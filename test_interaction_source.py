import json
import sqlite3
import unittest
from unittest.mock import patch, Mock
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event

from interaction_source import watch_interactions
from uia_attention import ApprovalProbe

from interaction_source import ApprovalState, Attention, Question, open_attention, pending_questions, question_records


class PendingQuestionsTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute("""CREATE TABLE thread_items (
            thread_id TEXT, turn_id TEXT, item_type TEXT, item_id TEXT,
            item_json TEXT, rollout_ordinal INTEGER)""")
        self.tasks = {"a": "ta", "b": "tb"}

    def insert(self, thread, turn, kind, item, payload, ordinal):
        self.db.execute("INSERT INTO thread_items (thread_id,turn_id,item_type,item_id,item_json,rollout_ordinal) VALUES (?, ?, ?, ?, ?, ?)",
                        (thread, turn, kind, item, json.dumps(payload), ordinal))

    def question(self, thread, turn, item, ordinal):
        self.insert(thread, turn, "agentMessage", item,
                    {"questions": [{"id": "q", "question": "Choose?"}]}, ordinal)

    def reply(self, thread, turn, item, ordinal):
        self.insert(thread, turn, "userMessage", "reply",
                    {"content": [{"text": "<send_user_message_question_reply>"
                                  + json.dumps([{"questionItemId": json.dumps(
                                      ["request_user_input_async", item, 0])}])
                                  + "</send_user_message_question_reply>"}]}, ordinal)

    def test_damaged_rows_do_not_hide_other_requests(self):
        self.question("a", "ta", "call_1", 1)
        for kind in ("agentMessage", "userMessage"):
            self.db.execute("INSERT INTO thread_items VALUES ('b','tb',?,'call_bad','{',2)", (kind,))
        self.question("b", "tb", "call_2", 3)
        self.assertEqual(pending_questions(self.db,self.tasks), {("a","call_1"),("b","call_2")})

    def test_concurrent_questions(self):
        self.question("a", "ta", "call_1", 1)
        self.question("a", "ta", "call_2", 2)
        self.question("b", "tb", "call_3", 1)
        self.assertEqual(pending_questions(self.db, self.tasks),
                         {("a", "call_1"), ("a", "call_2"), ("b", "call_3")})
        self.reply("a", "ta", "call_1", 3)
        self.assertEqual(pending_questions(self.db, self.tasks),
                         {("a", "call_2"), ("b", "call_3")})

    def test_away_from_computer_does_not_dismiss_async_question(self):
        self.db.execute("ALTER TABLE thread_items ADD COLUMN created_at_ms INTEGER")
        start = 1800000000
        self.insert("a", "ta", "agentMessage", "call_away",
                    {"questions": [{"title": "Choose?"}], "delivery": "async"}, 1)
        self.db.execute("UPDATE thread_items SET created_at_ms=?", (start*1000,))
        for age in (59, 60, 61, 300, 3600):
            with self.subTest(age=age), patch("time.time", return_value=start+age):
                self.assertEqual(pending_questions(self.db,self.tasks), {("a","call_away")})
        self.assertFalse(pending_questions(self.db, {"a":"next_turn"}))
        self.reply("a", "ta", "call_away", 2)
        self.assertFalse(pending_questions(self.db,self.tasks))

    def test_only_async_questions_are_dismissible_in_display_order(self):
        for item,ordinal in (("call_a",4),("call_b",2)):
            self.insert("a","ta","agentMessage",item,dict(questions=[{}],delivery="async"),ordinal)
        self.question("b","tb","call_b",1)
        records = question_records(self.db,self.tasks)
        self.assertEqual(records, (Question("a","ta","call_b",True), Question("a","ta","call_a",True),
                                   Question("b","tb","call_b",False)))
        attention = Attention(True,("a","b"),False,records)
        self.assertEqual(attention.dismissible(), records[0])
        self.assertEqual(attention.without(records[:1]).dismissible(), records[1])
        last = attention.without(records[:2])
        self.assertEqual(last.threads, ("b",))
        self.assertIsNone(last.dismissible())
        self.assertEqual(len(pending_questions(self.db,self.tasks)),3)

    def test_same_id_in_different_threads(self):
        self.question("a", "ta", "call_same", 1)
        self.question("b", "tb", "call_same", 1)
        self.reply("a", "ta", "call_same", 2)
        self.assertEqual(pending_questions(self.db, self.tasks), {("b", "call_same")})

    def test_ordinary_message_mention_is_not_reply(self):
        self.question("a", "ta", "call_1", 1)
        self.insert("a", "ta", "userMessage", "ordinary",
                    {"content": [{"text": "Please explain call_1"}]}, 2)
        self.assertEqual(pending_questions(self.db, self.tasks), {("a", "call_1")})

    def test_finished_turn_excluded(self):
        self.question("a", "old", "call_old", 1)
        self.question("b", "tb", "call_b", 1)
        self.assertEqual(pending_questions(self.db, self.tasks), {("b", "call_b")})
        self.assertEqual(pending_questions(self.db, {}), set())

    def test_out_of_order_inserts_use_ordinal(self):
        self.reply("a", "ta", "call_1", 3)
        self.question("a", "ta", "call_1", 1)
        self.question("a", "ta", "call_2", 4)
        self.assertEqual(pending_questions(self.db, self.tasks), {("a", "call_2")})

    def test_reply_before_question_does_not_close_it(self):
        self.question("a", "ta", "call_1", 3)
        self.reply("a", "ta", "call_1", 1)
        self.assertEqual(pending_questions(self.db, self.tasks), {("a", "call_1")})

    def test_empty_questions_and_invalid_id_ignored(self):
        self.insert("a", "ta", "agentMessage", "call_empty", {"questions": []}, 1)
        self.question("a", "ta", "ordinary", 2)
        self.assertEqual(pending_questions(self.db, self.tasks), set())

    def test_reply_with_other_id_in_answer(self):
        self.question("a", "ta", "call_1", 1)
        self.question("a", "ta", "call_2", 2)
        self.insert("a", "ta", "userMessage", "reply", {"content": [{"text":
            '<send_user_message_question_reply>' + json.dumps([{
                "questionItemId": json.dumps(["request_user_input_async", "call_1", 0]),
                "answer": "call_2"
            }]) + '</send_user_message_question_reply>'}]}, 3)
        self.assertEqual(pending_questions(self.db, self.tasks), {("a", "call_2")})


class AttentionTests(unittest.TestCase):
    ident = "12345678-1234-1234-1234-123456789abc"

    @patch("interaction_source.current_question_threads")
    @patch("interaction_source.os.startfile", create=True)
    @patch("interaction_source.focus_desktop")
    def test_no_pending(self, focus, launch, current):
        for pending in (None, False):
            open_attention(Attention(pending, (self.ident,), True))
        focus.assert_not_called()
        launch.assert_not_called()
        current.assert_not_called()

    @patch("interaction_source.current_question_threads")
    @patch("interaction_source.os.startfile", create=True)
    @patch("interaction_source.focus_desktop")
    def test_focus_only(self, focus, launch, current):
        open_attention(Attention(True, (self.ident,), True))
        open_attention(Attention(True, (), False))
        self.assertEqual(focus.call_count, 2)
        launch.assert_not_called()

    @patch("interaction_source.current_question_threads")
    @patch("interaction_source.os.startfile", create=True)
    @patch("interaction_source.focus_desktop")
    def test_recheck_and_deduplicate(self, focus, launch, current):
        current.return_value = {self.ident}
        details = Attention(True, (self.ident, self.ident), False)
        open_attention(details)
        current.assert_called_once()
        launch.assert_called_once_with("codex://threads/" + self.ident)
        launch.reset_mock()
        current.return_value = set()
        open_attention(details)
        launch.assert_not_called()


class ApprovalStateTests(unittest.TestCase):
    def setUp(self):
        self.state = ApprovalState()
        self.host = (100, 1000)

    def test_unknown_never_creates_approval(self):
        self.assertFalse(self.state.update(self.host, {"a": "1"}, None))
        self.assertFalse(self.state.update(self.host, {"a": "1"}, False))

    def test_unknown_retains_until_all_original_tasks_end(self):
        self.assertTrue(self.state.update(self.host, {"a": "1", "b": "2"}, True))
        self.assertTrue(self.state.update(self.host, {"a": "1", "b": "2"}, None))
        self.assertTrue(self.state.update(self.host, {"b": "2", "c": "3"}, None))
        self.assertFalse(self.state.update(self.host, {"c": "3"}, None))

    def test_host_restart_clears(self):
        self.assertTrue(self.state.update(self.host, {"a": "1"}, True))
        self.assertFalse(self.state.update((101, 1001), {"a": "1"}, None))

    def test_explicit_false_clears(self):
        self.assertTrue(self.state.update(self.host, {"a": "1"}, True))
        self.assertFalse(self.state.update(self.host, {"a": "1"}, False))
        self.assertFalse(self.state.update(self.host, {"a": "1"}, None))

    def test_new_turn_same_thread_clears(self):
        self.assertTrue(self.state.update(self.host, {"a": "1"}, True))
        self.assertFalse(self.state.update(self.host, {"a": "2"}, None))


class MonitorRecoveryTests(unittest.TestCase):
    def test_end_during_probe_and_reconnect(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)/"state.db"
            db = sqlite3.connect(path)
            try:
                db.executescript("""
                    CREATE TABLE thread_turns(thread_id,turn_id,status,started_at,rollout_ordinal);
                    CREATE TABLE thread_items(thread_id,turn_id,item_type,item_id,item_json,rollout_ordinal);
                    INSERT INTO thread_turns VALUES ('a','1','inProgress',20,1);
                """)
                stop = Event()
                host = Mock()
                host.alive.side_effect = [True, True, True, True, False, True, True]
                observations = []
                def probe():
                    if not observations:
                        db.execute("INSERT INTO thread_turns VALUES ('a','2','inProgress',30,2)")
                        db.commit()
                    return True
                def observe(details):
                    observations.append(details)
                    if len(observations)==4:
                        stop.set()
                with patch("interaction_source.history_path",return_value=path), \
                     patch("interaction_source.desktop_host",side_effect=[(1,10),(2,25)]), \
                     patch("interaction_source.ProcessHandle",return_value=host), \
                     patch("interaction_source.ApprovalProbe") as cls, patch.object(stop,"wait"):
                    cls.return_value.sample.side_effect = probe
                    watch_interactions(stop,lambda _:None,observe)
                self.assertEqual([d.pending for d in observations], [False, True, False, True])
                self.assertEqual(host.close.call_count,2)
            finally:
                db.close()

    def test_worker_reconnect_cycles_do_not_wait_forever(self):
        worker = ApprovalProbe()
        for _ in range(100):
            proc = worker._process = Mock()
            reader = worker._reader = Mock()
            worker._stop()
            reader.join.assert_called_once_with(timeout=0.3)
            proc.stdin.close.assert_called_once()
            self.assertIsNone(worker._process)


if __name__ == "__main__":
    unittest.main()
