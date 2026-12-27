from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from pet_visuals import overlay_position, quota_tooltip_text
from type_b import prefs


class HoverTests(unittest.TestCase):
    def test_plan_controls_hover_rows_even_when_five_hour_is_missing(self):
        import tkinter as tk
        from pet_visuals import quota_box, update_quota
        from type_b import data
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        rows = quota_box(root)
        for plan, count in (("plus",2),("prolite",1),("pro",1),(None,2),("plus",2)):
            status = data._quota(dict(plan_type=plan),None,"live",False)
            status.update(weekly=96,weekly_reset=2000000000)
            text = quota_tooltip_text(status,now=100)
            update_quota(rows,text)
            self.assertEqual(len(text.splitlines()),count)
            self.assertEqual(bool(rows[0][0].winfo_manager()),count==2)
            self.assertIn("96%",rows[1][1]["text"])
            self.assertIn("重置",rows[1][2]["text"])

    def test_corner_placement_reserves_question_on_both_monitors(self):
        for origin in (-1280, 0):
            work = (origin, 0, origin+1280, 720)
            for x in (origin, origin+1064):
                for y in (0, 483):
                    pet = (x, y, x+216, y+237)
                    a,b = overlay_position(pet,work,(54,56),above_first=True)
                    left,top = overlay_position(pet,work,(260,68),obstacle=(a,b,a+54,b+56))
                    self.assertTrue(origin <= left <= origin+1280-260)
                    self.assertTrue(0 <= top <= 720-68)
                    self.assertTrue(left+260 <= a or left >= a+54 or top+68 <= b or top >= b+56)
                    self.assertTrue(left+260 <= x or left >= x+216 or top+68 <= y or top >= y+237)

    def test_tip_distinguishes_empty_from_zero(self):
        data = dict(five_hour=0, five_hour_reset=200, weekly=88, weekly_reset=100)
        for lang in ("zh","en"):
            first,second = quota_tooltip_text(data,now=110,language=lang).splitlines()
            self.assertIn("0%",first)
            self.assertNotIn("88%",second)
            self.assertIn("—",second)

    def test_tray_modes_shared_both_ways_without_clobbering_focus(self):
        with TemporaryDirectory() as folder:
            home = Path(folder)
            with patch.multiple(prefs, HOME=home,FILE=home/"type-b.json"):
                prefs.save(focus=True)
                prefs.save(tray_mode="weekly",tray_tip="native")
                self.assertEqual((home/"tray-mode.txt").read_text(),"weekly")
                self.assertEqual((home/"tray-tip.txt").read_text(),"native")
                (home/"tray-mode.txt").write_text("auto\r\n",encoding="utf-8-sig")
                (home/"tray-tip.txt").write_text("custom")
                settings=prefs.read()
                self.assertEqual((settings["tray_mode"],settings["tray_tip"]),("auto","custom"))
                self.assertTrue(settings["focus"])
