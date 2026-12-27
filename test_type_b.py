import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from type_b import analytics, companion, data, sprites


class QuotaTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32", "Windows region animation")
    def test_popup_reverse_and_reduced_motion(self):
        from type_b import reveal
        from unittest.mock import Mock
        root = Mock()
        popup = reveal.Reveal(root)
        popup.paint = Mock()
        with patch.object(reveal.time,"monotonic",side_effect=[0, .09, .09, .09]):
            popup.toggle(True, False)
            # At 90ms CSS ease-out (.2,.8,.2,1) is already near its target.
            self.assertAlmostEqual(popup.fraction, .94608, places=4)
            at_reversal = popup.fraction
            popup.toggle(False, False)
            self.assertEqual(popup.fraction, at_reversal)
        root.after_cancel.assert_called_once()
        popup.toggle(False, True)
        self.assertEqual(popup.fraction, 0)
        self.assertIsNone(popup.timer)

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_per_pixel_alpha_and_sleep_sheet(self):
        for name, count in sprites.COUNTS.items():
            frames = sprites.frames(name)
            self.assertEqual(len(frames), count)
            for pixels in frames:
                alpha = pixels[3::4]
                self.assertGreater(sum(a > 128 for a in alpha), 8000, name)
                self.assertGreater(alpha.count(0), 5000, name)
                self.assertGreater(sum(0 < a < 255 for a in alpha), 100, name)
                for channel in range(3):
                    self.assertTrue(all(v <= a for v,a in zip(pixels[channel::4], alpha)), name)

    def test_bars_keep_last_sample_zero_and_gaps(self):
        points = [(1,80,10), (9,0,10), (30,94,50)]
        self.assertEqual(analytics._bars(points,0,30,3), {0:points[1], 2:points[2]})

    def test_windows_identified_by_duration_and_stale_value_hidden(self):
        snapshot = dict(primary=dict(window_minutes=10080, used_percent=27, resets_at=200),
                        secondary=dict(window_minutes=300, used_percent=8, resets_at=100),
                        reset_count=0)
        with patch.object(data.time, "time", return_value=100):
            result = data._quota(snapshot, None, "cache", False)
        self.assertIsNone(result["five_hour"])
        self.assertEqual(result["weekly"], 73)
        self.assertEqual(result["credits"], 0)

    def test_offline_preserves_cache_and_reports_failure(self):
        with patch.object(data.account, "login_state", return_value=("A", 1)), \
             patch.object(data._meter, "read_live_limits", side_effect=OSError), \
             patch.object(data._meter, "current_snapshot", return_value=({"scope":"A"}, None, True)):
            result = data.load_quota(live=True)
        self.assertTrue(result["error"])
        self.assertEqual(result["source"], "cache")
        self.assertIsNone(result["weekly"])

    def test_history_preserves_zero_and_cycle_boundary(self):
        samples = [(1, (0, 3)), (2, (None, None)), (4, (100, 8))]
        points = analytics._history(samples, 1, 4)
        self.assertEqual(len(points), 2)
        self.assertEqual(analytics._reset_between(*points), 3)

    def test_waiting_first_and_thread_destination(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.db"
            db = sqlite3.connect(path)
            db.execute("CREATE TABLE thread_turns(thread_id, turn_id, started_at, status, model, rollout_ordinal)")
            db.execute("INSERT INTO thread_turns VALUES ('chat', 'turn', NULL, 'completed', NULL, 1)")
            db.commit()
            db.close()
            running = [("a", dict(status="working")), ("b", dict(status="interaction"))]
            with patch.object(data.interaction_source, "history_path", return_value=path), \
                 patch.object(data, "_running", return_value=(True, running)):
                connected, tasks = data.load_tasks()
            self.assertTrue(connected)
            self.assertEqual([task["thread_id"] for task in tasks], ["b", "a", "chat"])
            self.assertEqual(tasks[-1]["id"], "turn")

    def test_frame_bounds_and_reduced_motion(self):
        for action, count in sprites.COUNTS.items():
            for tick in range(600):
                self.assertIn(companion.frame_index(action, tick / 30), range(count))
                self.assertEqual(companion.frame_index(action, tick / 30, True), 0)
