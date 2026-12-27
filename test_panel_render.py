import sys
import unittest
from unittest.mock import Mock, patch


@unittest.skipUnless(sys.platform == "win32", "Windows panel")
class PanelRenderTests(unittest.TestCase):
    def test_quick_gauge_shows_weekly_when_short_reading_is_missing(self):
        import tkinter as tk
        from types import SimpleNamespace
        from type_b import quick

        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        frame = tk.Frame(root, bg="#151515")
        callbacks = []
        app = SimpleNamespace(data={"five_hour": None, "weekly": 99}, prefs={},
                              mint="#55ccbb", lav="#bb99ee", muted="#888888", text="#eeeeee",
                              rose="#ee8899", border="#444444", gold="#eecc44", s=int,
                              tr=lambda zh, en: zh, bind_reading=callbacks.append)
        gauge = quick.orbit(frame, app, hero=True)
        for short, week, expected in ((None, 99, "99%"), (None, 0, "0%"),
                                      (80, 99, "80%"), (None, None, "—")):
            app.data.update(five_hour=short, weekly=week)
            callbacks[0](1)
            labels = [i for i in gauge.find_all() if gauge.type(i) == "text"]
            self.assertEqual([gauge.itemcget(i, "text") for i in labels], [expected])
            self.assertEqual(gauge.itemcget(labels[0], "fill"), app.text)

    def test_stair_steps_break_on_gap_and_reset(self):
        from type_b.drawer import _series
        points = [(1,(99,8000)),(10,(95,8000)),(15,(None,8000)),
                  (25,(90,8000)),(4100,(85,8000)),(8001,(100,26000))]
        runs, resets = _series(points,0,9000)
        self.assertEqual(runs, [[(1,99),(10,99),(10,95)],[(25,90)],[(4100,85)],[(8001,100)]])
        self.assertEqual(resets,{8000})

    def test_round3_size_and_stacking(self):
        import runpy
        from pathlib import Path
        with patch.object(sys, "path", sys.path.copy()):
            geometry = runpy.run_path(str(Path(__file__).parent / "type_b/panel.pyw"))["popup_geometry"]
        for scale in (1, 1.25, 1.5, 2):
            width,height,extra = geometry(scale, 2560, 1490, 1600)
            self.assertEqual(width-extra, round(404*scale))
            self.assertEqual(extra, round(356*scale))
            self.assertEqual(height, round(588*scale))
        self.assertEqual(geometry(1, 1366, 728, 768), (760,588,356))
        self.assertEqual(geometry(1.5, 1366, 708, 768), (606,663,0))
        self.assertEqual(geometry(1, 819, 900, 940), (404,588,0))

    def test_popup_and_hub_keep_the_same_native_wrapper(self):
        import tkinter as tk
        from type_b import chrome

        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        window = chrome.PanelWindow(root)
        for compact in (True, False, True, False):
            window.mode(compact)
            root.update_idletasks()
            self.assertEqual(chrome.hwnd(root), window.handle)
            style = chrome.user32.GetWindowLongW(window.handle, -16)
            extended = chrome.user32.GetWindowLongW(window.handle, -20)
            self.assertEqual(bool(style & 0x80000000), compact)
            self.assertEqual(bool(extended & 0x80), compact)
            self.assertEqual(bool(style & 0x40000), not compact)

    def test_analytics_keeps_explicit_window_icons_across_theme_and_mode_changes(self):
        import ctypes
        import runpy
        import tkinter as tk
        from ctypes import wintypes
        from pathlib import Path

        with patch.object(sys, "path", sys.path.copy()):
            panel = runpy.run_path(str(Path(__file__).parent / "type_b/panel.pyw"))
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        cls = panel["Panel"]
        send = ctypes.WinDLL("user32").SendMessageW
        send.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
        send.restype = wintypes.HICON
        with patch.object(cls, "launch"), patch.object(root, "after"), \
                patch.object(root, "focus_force"), patch.object(root, "lift"), \
                patch.object(panel["chrome"].PanelWindow, "show"), \
                patch.object(panel["prefs"], "read", return_value=dict(panel["prefs"].DEFAULTS, theme="dark", language="zh")), \
                patch.object(panel["mmap"], "mmap", return_value=bytearray(1)):
            app = cls(root)

            def window_icons():
                handle = panel["chrome"].hwnd(root)
                return tuple(send(handle, 0x007F, size, 0) for size in (0, 1))  # WM_GETICON

            app.go("analytics")
            icons = window_icons()
            self.assertTrue(all(icons), icons)
            app.prefs["theme"] = "light"
            app.redraw()
            self.assertEqual(window_icons(), icons)
            app.go("quick")
            app.go("analytics")
            self.assertEqual(window_icons(), icons)

    def test_hub_switch_preserves_controls_and_releases_old_page(self):
        import runpy
        import tkinter as tk
        from pathlib import Path

        with patch.object(sys, "path", sys.path.copy()):
            panel = runpy.run_path(str(Path(__file__).parent / "type_b/panel.pyw"))
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        cls = panel["Panel"]
        with patch.object(cls, "launch"), patch.object(root, "deiconify"), patch.object(root, "after"), \
                patch.object(panel["prefs"], "read", return_value=dict(panel["prefs"].DEFAULTS, language="zh")), \
                patch.object(panel["mmap"], "mmap", return_value=bytearray(1)):
            app = cls(root)
        app.page = "overview"
        app.redraw(reset=True)
        nav, button, old = app.nav, app.refresh_button, app.viewport
        app.page = "tasks"
        app.redraw(reset=True)
        self.assertIs(app.nav, nav)
        self.assertIs(app.refresh_button, button)
        self.assertFalse(old.winfo_exists())
        self.assertEqual(app.content.winfo_children(), [app.viewport])

    def test_ring_edges_have_intermediate_colors(self):
        from type_b.rings import raster
        for size in (204, 255, 306):
            image = raster(size, "#000000", "#303030", "#ffee00",
                           ((74, 10, 58, "#ffffff", None), (54, 9, 76, "#bbbbbb", None)))
            rgb = image.split(b"\n", 3)[3]
            self.assertEqual(len(rgb), 3 * size * size)
            self.assertGreater(len(set(rgb[::3])), 16)

    def test_reveal_only_invalidates_new_strip(self):
        from type_b import reveal
        with patch.object(reveal, "user") as user, patch.object(reveal, "gdi"):
            user.GetParent.return_value = 1
            root = Mock()
            root.winfo_id.return_value = 1
            animation = reveal.Reveal(root)
            animation.layout(680, 520, 290, False)
            animation.fraction = .5
            animation.paint()
            animation.paint()
            animation.fraction = 0
            animation.paint()
            self.assertEqual(user.SetWindowRgn.call_count, 3)
            self.assertFalse(user.SetWindowRgn.call_args.args[2])
            user.RedrawWindow.assert_called_once()
            strip = user.RedrawWindow.call_args.args[1]._obj
            self.assertEqual((strip.left, strip.right), (145, 290))
