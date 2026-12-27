import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch


@unittest.skipUnless(sys.platform == "win32", "Windows companion")
class PearlControls(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        from type_b import pearl
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.actions = []
        self.model = tk.Menu(self.root, tearoff=False)
        for i, name in enumerate(("Focus", "Move", "Restore", None, "Exit")):
            if name is None:
                self.model.add_separator()
            else:
                self.model.add_command(label=name, command=lambda i=i:self.actions.append(i))
        self.model.entryconfigure(1, state="disabled")
        self.popup = pearl.Shortcuts(self.root, self.model, dict(theme="light", focus=True))

    def test_keyboard_skips_disabled_monitor_and_separator(self):
        p = self.popup
        p.step(1)
        self.assertEqual(p.selected,0)
        p.step(1)
        self.assertEqual(p.selected,2)
        p.invoke(1)
        self.assertEqual(self.actions,[])
        p.invoke(p.selected)
        self.assertEqual(self.actions,[2])
        self.assertFalse(p.winfo_exists())

    def test_pointer_cancel_and_grab_cleanup(self):
        p = self.popup
        p.attributes("-alpha",0)
        p.attributes("-topmost",False)
        with patch.object(p,"focus_force"):
            p.post(100,100)
            self.root.update_idletasks()
        self.assertIs(p.grab_current(),p)
        p.arm(4)
        event=SimpleNamespace(x_root=p.winfo_rootx()-10,y_root=p.winfo_rooty()-10)
        p.release(event,4)
        self.assertIsNone(p.armed)
        p.outside(event)
        self.assertEqual(self.actions,[])
        self.assertIsNone(self.root.grab_current())

    def test_focus_click_invokes_exactly_once(self):
        p=self.popup
        p.attributes("-alpha",0)
        p.attributes("-topmost",False)
        p.update_idletasks()
        p.deiconify()
        p.update()
        row=p.rows[0]
        row.event_generate("<ButtonPress-1>",x=3,y=3)
        row.event_generate("<ButtonRelease-1>",x=3,y=3)
        self.assertEqual(self.actions,[0])

    def test_quota_rows_reappear_after_single_window(self):
        import tkinter as tk
        from pet_visuals import quota_box, quota_tooltip_text, update_quota
        from type_b import pearl
        rows=quota_box(tk.Frame(self.root),"dark")
        update_quota(rows,quota_tooltip_text(dict(plan_type="pro",weekly=61)))
        self.assertEqual(rows[0][1].winfo_manager(),"")
        update_quota(rows,quota_tooltip_text(dict(plan_type="plus",weekly_unlimited=True,five_hour=0)))
        self.assertEqual(rows[0][1].winfo_manager(),"grid")
        self.assertEqual(rows[0][1]["fg"],pearl.COLORS["dark"]["accent-rose"])
        self.assertEqual(rows[1][1]["text"],"∞")
        update_quota(rows,quota_tooltip_text(dict(plan_type="pro",weekly=62,five_hour=56)))
        self.assertEqual(rows[0][1]["fg"],pearl.COLORS["dark"]["accent-5h"])
        self.assertEqual(rows[1][1]["fg"],pearl.COLORS["dark"]["accent-wk"])
