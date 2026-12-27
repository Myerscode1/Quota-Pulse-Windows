from datetime import datetime
from pathlib import Path
import runpy
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from type_b import budget, motion, quota_service, samples, soft_notice, sprites


class SoftNoticeTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 20, 9).timestamp()
        end = self.now+4*86400
        self.data = dict(scope="demo", weekly=45, weekly_reset=end, observed=self.now,
                         budget_start=[self.now,60,end], five_hour=19,
                         five_hour_reset=self.now+3600, source="live")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(quota_service, "HOME", Path(tmp.name)))
        self.enterContext(patch.object(samples, "path", return_value=Path(tmp.name)/"history.sqlite"))
        self.enterContext(patch.object(samples.account, "current_scope", return_value="demo"))

    def test_opening_comes_from_first_live_sample_per_day_and_cycle(self):
        with patch.object(samples.time, "time", return_value=self.now):
            self.assertIsNone(samples.record(dict(self.data,scope="another")))
            samples.record(dict(self.data,weekly=60))
            later = samples.record(dict(self.data,observed=self.now+90))
            self.assertEqual(list(later), self.data["budget_start"])
            self.assertEqual(samples.record(dict(self.data,observed=self.now+100,
                                                 weekly_reset=self.now+6*86400))[1],45)
            self.assertEqual(samples.record(dict(self.data,observed=self.now+86400))[1],45)

    def test_daily_reserve_frozen_and_inner_hand_is_time(self):
        plan = budget.daily(self.data,{},self.now)
        self.assertEqual((plan.days,plan.amount,plan.target),(4,15,45))
        self.assertEqual(budget.marker(dict(self.data,weekly=41),{},self.now+3600,"weekly"),.45)
        self.assertEqual(budget.marker(self.data,{},self.now,"five_hour"),.8)
        self.assertEqual(budget.marker(self.data,dict(daily_notice=False),self.now,"weekly"),.4286)
        self.assertIsNone(budget.marker(dict(self.data,five_hour=None),{},self.now,"five_hour"))

    def test_manual_override_is_local_to_day_scope_and_cycle(self):
        plan = budget.daily(self.data,{},self.now)
        opts = dict(daily_amounts=budget.overrides({},plan,22.5))
        self.assertEqual(budget.daily(self.data,opts,self.now).target,37.5)
        self.assertFalse(budget.daily(dict(self.data,scope="other"),opts,self.now).manual)
        self.assertIsNone(budget.daily(dict(self.data,weekly_reset=self.now+5),opts,self.now))
        tomorrow = self.now+86400
        self.assertIsNone(budget.daily(self.data,opts,tomorrow))
        another = dict(self.data,budget_start=[tomorrow,45,self.data["weekly_reset"]])
        self.assertEqual(budget.daily(another,opts,tomorrow).target,30)
        self.assertEqual(budget.overrides(opts,plan,None),{})

    def test_thresholds_and_missing_windows(self):
        self.assertEqual(len(budget.due(self.data,{},self.now)),2)
        high = dict(self.data,weekly=45.1,five_hour=20)
        self.assertFalse(budget.due(high,{},self.now))
        self.assertEqual(len(budget.due(high,dict(short_limit=21),self.now)),1)
        self.assertFalse(budget.due(self.data,dict(short_notice=False,daily_notice=False),self.now))
        self.assertEqual(len(budget.due(dict(self.data,weekly=None),{},self.now)),1)
        self.assertEqual(len(budget.due(dict(self.data,five_hour=None),{},self.now)),1)
        for change in (dict(scope=None),dict(source="cache"),dict(error=True),
                       dict(observed=self.now-130),dict(weekly_unlimited=True,five_hour_reset=self.now)):
            self.assertFalse(budget.due(dict(self.data,**change),{},self.now))

    def test_muted_critical_and_switched(self):
        player = soft_notice.Notices()
        player.observe(self.data,{"quiet":True},self.now)
        self.assertFalse(player.pending)
        player.observe(self.data,{},self.now)
        player.observe({}, {}, self.now)
        self.assertFalse(player.pending)
        player.observe(dict(self.data,five_hour=10),{},self.now)
        self.assertFalse(player.pending)
        player.observe(self.data,{},self.now)
        self.assertFalse(player.pending)
        player.observe(dict(self.data,scope="other"),{},self.now)
        self.assertEqual(len(player.pending),2)

    @unittest.skipUnless(sys.platform=="win32","GDI+")
    def test_combined_once_across_restarts_and_defer_while_busy(self):
        player = soft_notice.Notices()
        player.observe(self.data,{},self.now)
        frames = sprites.notice_frames()
        self.assertEqual((len(frames),len(frames[0])),(90,192*208*4))
        blank = bytes(len(frames[0]))
        def paint(t,action="idle"):
            return player.paint(motion.Pose(action),blank,self.now+t,t,False,False)
        self.assertEqual(paint(0,"pending"),blank)
        self.assertFalse(player.seen)
        paint(1)
        self.assertEqual(paint(2),frames[30])
        self.assertEqual(paint(4),blank)
        restarted = soft_notice.Notices()
        restarted.observe(self.data,{},self.now+4)
        self.assertFalse(restarted.pending)
        restarted.observe(dict(self.data,five_hour_reset=self.now+18000),{},self.now+4)
        self.assertEqual(len(restarted.pending),1)
        self.assertEqual(restarted.paint(motion.Pose("magic"),blank,self.now+4,4,True,False),frames[37])
        self.assertEqual(restarted.paint(motion.Pose("magic"),blank,self.now+6,6,True,False),blank)

    @unittest.skipUnless(sys.platform=="win32","GDI+")
    def test_work_notice_tracks_the_live_cast_and_blink(self):
        player = soft_notice.Notices()
        player.observe(self.data, {}, self.now)
        painter = sprites.Painter()
        def paint(pose, t):
            base = painter.frame(pose)
            frame = player.paint(pose, base, self.now+t, t, False, False)
            if t in (0, 3):
                self.assertEqual(frame, base)
            # Neither breathing nor the silhouette can be taken from the idle warning.
            self.assertTrue(frame[3::4] == base[3::4], (pose.orb, t))
            self.assertTrue(frame[:70*768] == base[:70*768])
            self.assertTrue(frame[138*768:] == base[138*768:])
            for y in range(70,138):
                row = y*768
                self.assertTrue(base[row:row+68*4] == frame[row:row+68*4])
                self.assertTrue(base[row+124*4:row+768] == frame[row+124*4:row+768])
            if pose.frame:
                self.assertTrue(frame[70*768:88*768] == base[70*768:88*768])
            return frame
        paint(motion.magic_pose(1), 0)
        for i in range(motion.ORB_FRAMES):
            pose = motion.Pose("magic", orb=i, breath=i%motion.MAGIC_BREATH_FRAMES)
            for t in (.1, .36, 1.1, 2.4, 2.9):
                frame = paint(pose, t)
                if t == 1.1:
                    lit = frame
                    gold = [frame[4*(y*192+96)+2]-frame[4*(y*192+96)] for y in range(101,125)]
                    self.assertGreater(max(gold), 100)
            for lid in (1,2):
                blink = paint(pose._replace(frame=lid), 1.1)
                self.assertTrue(blink[90*768:] == lit[90*768:])
        paint(motion.magic_pose(4), 3)
        self.assertIsNone(player.started)

    @unittest.skipUnless(sys.platform=="win32","Tk")
    def test_settings_no_longer_duplicate_dashboard(self):
        import tkinter as tk
        with patch.object(sys, "path", sys.path.copy()):
            mod = runpy.run_path(str(Path(__file__).parent/"type_b/panel.pyw"))
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        app = mod["Panel"].__new__(mod["Panel"])
        app.root, app.scale, app.readings = root, 1, []
        app.prefs = dict(mod["prefs"].DEFAULTS, language="zh")
        app.data = self.data
        app.save = Mock()
        for key, value in zip(("bg","surface","text","muted","lav","mint","gold","rose",
                               "border","elevated","subtle"),mod["PALETTES"]["dark"]):
            setattr(app,key,value)
        def controls(widget):
            yield widget
            for child in widget.winfo_children():
                yield from controls(child)
        with patch.object(time,"time",return_value=self.now):
            app.settings(root)
            self.assertFalse(any(isinstance(w,tk.Scale) for w in controls(root)))
            self.assertNotIn("白龙软提醒",[w["text"] for w in controls(root) if isinstance(w,tk.Label)])
            app.save.assert_not_called()
