import base64
import io
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import runpy
from queue import Queue
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from type_b import account, data, samples


class AccountTests(unittest.TestCase):
    def test_reset_dates_only_from_client(self):
        for details, expected in [
            (None, []), ([], []), ({"invalid": True}, []),
            ([None, {"status":"used","expiresAt":2000000001},
              {"status":"available","expiresAt":True},
              {"status":"available","expiresAt":2000000000}], [2000000000]),
        ]:
            with self.subTest(details=details):
                summary = {"availableCount": 2}
                if details is not None:
                    summary["credits"] = details
                proc = Mock()
                proc.stdout = io.StringIO(json.dumps({"id":1, "result":{}})+"\n"+
                    json.dumps({"id":2, "result":{"rateLimitResetCredits":summary}})+"\n")
                with patch.object(data._meter.shutil, "which", return_value="codex.exe"), \
                     patch.object(data._meter.subprocess, "Popen", return_value=proc), \
                     patch.object(Path, "read_text", side_effect=AssertionError("unexpected file read")), \
                     patch("socket.create_connection", side_effect=AssertionError("unexpected network call")):
                    self.assertEqual(data._meter.read_live_limits(), ({}, 2, expected))
                calls = [json.loads(c.args[0])["method"] for c in proc.stdin.write.call_args_list]
                self.assertEqual(calls, ["initialize", "initialized", "account/rateLimits/read"])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.enterContext(patch.dict(os.environ, CODEX_HOME=folder.name, LOCALAPPDATA=folder.name))
        self.auth = self.home / "auth.json"

    def login(self, name, plan="plus", user="one"):
        claims = {"https://api.openai.com/auth": {"chatgpt_plan_type":plan, "chatgpt_user_id":user}}
        payload = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
        self.auth.write_text(json.dumps({"tokens":{"account_id":name, "id_token":"x."+payload+".y"}}))
        return account.current_scope()

    def test_account_plan_and_workspace_user_separation(self):
        a = self.login("alpha")
        self.assertRegex(a, "^[a-f0-9]{64}$")
        self.assertEqual(a, self.login("alpha"))
        self.assertEqual(4, len({a, self.login("beta"), self.login("alpha", "pro"),
                                 self.login("alpha", user="two")}))

    def test_missing_or_invalid_login(self):
        for contents in (None, "{", "{}", '{"tokens":{"account_id":""}}'):
            if contents:
                self.auth.write_text(contents)
            with patch.object(data._meter, "read_live_limits") as read:
                self.assertIsNone(account.current_scope())
                self.assertEqual(data.load_quota(True)["source"], "none")
                read.assert_not_called()

    def test_account_change_during_live_query_discards_response(self):
        self.login("alpha")
        def query(**kwargs):
            self.login("beta")
            return {300:{"usedPercent":1}}, 8, [], "plus"
        with patch.object(data._meter, "read_live_limits", side_effect=query):
            result = data.load_quota(True)
        self.assertIsNone(result["credits"])
        self.assertIsNone(result["scope"])
        self.assertTrue(result["error"])

    def test_pro_alone_does_not_prove_unlimited(self):
        scope = self.login("alpha","pro")
        windows = {300:{"usedPercent":25}}
        with patch.object(data._meter, "read_live_limits", return_value=(windows, None, [], "pro")):
            result = data.load_quota(True)
            self.assertEqual(result["scope"],scope)
            self.assertEqual(result["plan_type"],"pro")
            self.assertFalse(result["weekly_unlimited"])
            windows[10080] = {"unlimited":True}
            self.assertTrue(data.load_quota(True)["weekly_unlimited"])

    def test_panel_discards_queued_plus_replies_after_upgrade(self):
        panel_class = runpy.run_path(str(Path(__file__).parent / "type_b/panel.pyw"))["Panel"]
        panel = panel_class.__new__(panel_class)
        panel.scope = old = self.login("fixture")
        now = time.time()
        old_status = dict(scope=old, observed=now, five_hour=73, five_hour_reset=now+9000)
        old_history = {300: [(now, (73, now+9000))], 10080: []}
        panel.data, panel.history = old_status, old_history
        panel.page, panel.root = "overview", Mock()
        panel.replies, panel.pending = Queue(), set()
        panel.approval, panel.approval_pending = [0], False
        panel.ticket, panel.busy = (old, 1), True
        panel.load_history, panel.redraw = Mock(), Mock()
        panel.replies.put(("history", (old, old_history)))
        new = self.login("fixture", "pro")
        panel.receive()
        self.assertEqual(panel.scope, new)
        self.assertIsNone(panel.data["five_hour"])
        self.assertEqual(panel.history, {300: [], 10080: []})
        self.assertFalse(panel.busy)
        panel.redraw.assert_called_once()

        panel.replies.put(("quota", (old, old_status, None)))
        panel.receive()
        self.assertIsNone(panel.data["five_hour"])
        self.assertFalse(panel.history[300])
        weekly = dict(scope=new, observed=now, weekly=98, weekly_reset=now+86400)
        panel.replies.put(("quota", (new, weekly, None)))
        panel.receive()
        for stale in (("quota", (old, old_status, None)), ("history", (old, old_history)),
                      ("request", (old, 2))):
            panel.replies.put(stale)
            panel.receive()
            self.assertEqual(panel.data, weekly)
            self.assertEqual(panel.history, {300: [], 10080: [(now, (98, now+86400))]})
            self.assertIsNone(panel.ticket)

    def test_scope_required_for_cache_and_logs(self):
        b = self.login("beta")
        a = self.login("alpha")
        now = datetime.now(timezone.utc)
        record = dict(primary=dict(window_minutes=300, used_percent=20, resets_at=now.timestamp()+100))
        for owner in (None, b, a):
            entry = dict(record,scope=owner)
            with patch.object(data._meter,"current_snapshot",return_value=(entry,now,True)), \
                 patch.object(data._meter,"quota_records",return_value=[(entry,now)]):
                self.assertEqual(data.load_quota()["five_hour"],80 if owner==a else None)
                self.assertEqual(len(data.load_history()[300]),int(owner==a))

    def test_legacy_and_other_scopes_not_merged(self):
        now = time.time()
        samples.path().parent.mkdir()
        with sqlite3.connect(samples.path()) as db:
            db.execute("CREATE TABLE samples AS SELECT 300, ?, 99, ?", (now,now+100))
        db.close()
        def rows():
            return samples.history(lambda:{})[300]
        a = self.login("alpha")
        status = dict(observed=now, five_hour_reset=now+100, five_hour=80)
        samples.record(status)
        self.assertFalse(rows())
        samples.record(dict(status,scope=a))
        self.assertEqual(rows(), [(now,(80,now+100))])
        b = self.login("beta")
        samples.record(dict(status, scope=a))
        self.assertFalse(rows())
        samples.record(dict(status, scope=b, five_hour=42))
        self.assertEqual(rows(), [(now,(42,now+100))])
        self.login("alpha")
        self.assertEqual(rows(), [(now,(80,now+100))])
