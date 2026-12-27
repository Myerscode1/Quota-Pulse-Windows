"""Status logo uses the same live quota rules as the desktop companion."""
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from type_b import budget, quota_bridge, workspace_view


class LogoTests(unittest.TestCase):
    now = 1800000000

    def setUp(self):
        self.data = dict(scope="sample", source="live", observed=self.now,
                         weekly=80, weekly_reset=self.now+4*86400,
                         five_hour=20, five_hour_reset=self.now+1200)
        self.data["budget_start"] = [self.now,80,self.data["weekly_reset"]]

    def test_thresholds_override_activity_and_release(self):
        self.assertEqual(budget.logo_state(self.data, {}, self.now), "normal")
        self.assertEqual(budget.logo_state(self.data, {}, self.now, True), "active")
        self.data["five_hour"] = 19
        self.assertEqual(budget.logo_state(self.data, {}, self.now, True), "low")
        self.assertEqual(budget.logo_state(self.data, {"short_limit":19}, self.now, True), "active")
        self.data.update(five_hour=None, weekly=70)
        plan = budget.daily(self.data, {}, self.now)
        options = {"daily_amounts":{plan.key:10}}
        self.assertEqual(budget.logo_state(self.data, options, self.now, True), "low")
        self.assertEqual(budget.logo_state(self.data, {}, self.now, True), "active")
        self.data["weekly"] = 60
        self.assertEqual(budget.logo_state(self.data, {}, self.now), "low")

    def test_critical_and_invalid_readings(self):
        options = dict(daily_notice=False,short_notice=False)
        for key in ("five_hour","weekly"):
            d = dict(self.data, **{key:10})
            self.assertEqual(budget.logo_state(d, options, self.now, True), "low")
            self.assertEqual(budget.logo_state(d, dict(options,quiet=True), self.now), "normal")
            for change in ({"source":"cache"},{"observed":self.now-121},{"scope":None},
                           {key+"_reset":self.now},{"error":True},{key:None},{key:11}):
                self.assertEqual(budget.logo_state(dict(d,**change), options, self.now, True), "active")
        self.assertEqual(budget.logo_state(dict(d,weekly_unlimited=True), {}, self.now), "normal")

    def test_panel_and_tray_agree(self):
        app = SimpleNamespace(connected=True,tasks=[{"status":"working"}],prefs={"theme":"light"},
                              data=self.data,approval_pending=False)
        buf = bytearray(1024)
        with patch.object(quota_bridge.mmap,"mmap",return_value=buf):
            bridge = quota_bridge.TrayBridge("test")
        for left, expected in [(12,"low"), (82,"active")]:
            self.data["five_hour"] = left
            logo = workspace_view.snapshot(app, "settings", self.now)["logo"]
            self.assertEqual(logo, expected)
            bridge.publish(dict(self.data,logo=logo,theme="light"))
            received = json.loads(buf[12:12+int.from_bytes(buf[4:8],"little")])
            self.assertEqual(received["logo"], expected)
            self.assertNotIn("budget_start", received)
        app.connected = False
        self.assertEqual(workspace_view.panel_logo(app,self.now),"normal")
