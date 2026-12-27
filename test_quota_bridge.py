import json
import runpy
import struct
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from type_b import quota_bridge


class BridgeTests(unittest.TestCase):
    def test_notification_only_routes_valid_local_threads(self):
        memory=bytearray(1024)
        with patch.object(quota_bridge.mmap,"mmap",return_value=memory):
            bridge=quota_bridge.TrayBridge("demo")
        card=dict(at=123,count=1,chat="项目进度",left=9,usage="已用 235K / 258.4K · 余 23.4K",
                  estimate="距预计压缩约 9.8K")
        bridge.publish(dict(context_notice=dict(card,thread_id="private",path="local")))
        size=struct.unpack_from("<I",memory,4)[0]
        self.assertEqual(json.loads(memory[12:12+size])["context_notice"],card)
        ident="12345678-1234-1234-1234-123456789abc"
        bridge.publish(dict(context_notice=dict(card,thread_id=ident)))
        size=struct.unpack_from("<I",memory,4)[0]
        self.assertEqual(json.loads(memory[12:12+size])["context_notice"],
                         dict(card,target="codex://threads/"+ident))
        bridge.publish(dict(context_notice=dict(card,thread_id=ident+"?redirect=other")))
        size=struct.unpack_from("<I",memory,4)[0]
        self.assertNotIn("target",json.loads(memory[12:12+size])["context_notice"])

    def test_visibility_requests_are_independent_of_refresh(self):
        memory=bytearray(1024)
        with patch.object(quota_bridge.mmap,"mmap",return_value=memory):
            bridge=quota_bridge.TrayBridge("test")
        for request,result in ((2,False),(1,True),(9,None)):
            memory[10]=request
            bridge.publish(dict(pet_visible=False))
            self.assertIs(bridge.visibility_request(),result)
            self.assertIsNone(bridge.visibility_request())
            self.assertFalse(bridge.refresh_requested())

    def test_session_snapshot_and_manual_refresh(self):
        memory = bytearray(1024)
        with patch.object(quota_bridge.mmap, "mmap", return_value=memory):
            bridge = quota_bridge.TrayBridge("test")
        bridge.publish(dict(five_hour=73, scope="A", expires=[1234]))
        revision, length = struct.unpack_from("<II", memory)
        self.assertEqual(revision, 2)
        status = json.loads(memory[12:12+length])
        self.assertEqual(status["five_hour"], 73)
        self.assertNotIn("scope", status)
        self.assertNotIn("expires", status)
        bridge.publish(dict(context_notice=dict(at=123,count=2,title="private",thread_id="id")))
        size=struct.unpack_from("<I",memory,4)[0]
        self.assertEqual(json.loads(memory[12:12+size])["context_notice"],dict(at=123,count=2))
        memory[8] = 1
        bridge.publish(None)
        self.assertTrue(bridge.refresh_requested())
        self.assertFalse(bridge.refresh_requested())
        revision, length = struct.unpack_from("<II", memory)
        self.assertEqual(revision, 6)
        self.assertIsNone(json.loads(memory[12:12+length])["five_hour"])

    def test_manual_display_does_not_mutate_cache_or_survive_expiry(self):
        status = dict(five_hour=73, five_hour_reset=200, weekly_present=False)
        self.assertTrue(quota_bridge.displayed(status, True, 100)["weekly_unlimited"])
        expired = quota_bridge.displayed(status, True, 201)
        self.assertIsNone(expired["five_hour"])
        self.assertFalse(expired.get("weekly_unlimited"))
        self.assertNotIn("weekly_unlimited", status)
        self.assertEqual(status["five_hour"], 73)

    @unittest.skipUnless(sys.platform == "win32", "Windows panel")
    def test_switch_clears_panel_before_new_account_has_samples(self):
        with patch.object(sys,"path",sys.path.copy()):
            cls = runpy.run_path(str(Path(__file__).parent/"type_b/panel.pyw"))["Panel"]
        panel = cls.__new__(cls)
        panel.scope, panel.ticket, panel.busy = "A", ("A",1), True
        panel.data = dict(five_hour=87, scope="A")
        panel.history = {300:[(1,(87,100))],10080:[]}
        panel.load_history = Mock()
        panel.apply_quota(("B", None, panel.ticket))
        self.assertFalse(panel.busy)
        self.assertIsNone(panel.data["five_hour"])
        self.assertEqual(panel.history, {300:[],10080:[]})
        panel.load_history.assert_called_once()
