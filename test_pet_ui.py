"""Resident capsule and quota card share no live credentials or independent timers."""
import ctypes
import sys
import time
import unittest

from type_b import budget, pet_ui


class CardDataTests(unittest.TestCase):
    def setUp(self):
        self.now = 1800000000
        end = self.now+4*86400
        self.status = dict(scope="fixture",plan_type="plus",weekly=68,weekly_reset=end,
                           budget_start=[self.now,80,end],five_hour=20,five_hour_reset=self.now+600)

    def rows(self, **options):
        return pet_ui.readings(self.status,options,self.now)

    def test_thresholds_track_both_dials_without_rounding(self):
        short,week = self.rows()
        self.assertEqual((short.threshold,week.threshold),(20,60))
        self.assertEqual(short.tone,"normal")
        plan = budget.daily(self.status,{},self.now)
        short,week=self.rows(short_limit=21,daily_amounts={plan.key:12})
        self.assertEqual((week.threshold,week.tone,short.tone),(68,"warn","warn"))
        self.assertEqual([x.threshold for x in self.rows(short_notice=False,daily_notice=False)],[None,None])
        self.status.update(weekly=9,five_hour=0)
        self.assertTrue(all(x.tone=="critical" for x in self.rows()))

    def test_pro_missing_expired_and_unlimited(self):
        self.status.update(plan_type="pro",five_hour=None)
        self.assertEqual([x.key for x in self.rows()],["weekly"])
        self.status.update(weekly_reset=self.now)
        self.assertEqual(self.rows()[0].tone,"missing")
        self.status.update(plan_type="plus",weekly_unlimited=True)
        self.assertEqual([x.tone for x in self.rows()],["missing","unlimited"])
        self.assertTrue(all(x.threshold is None for x in self.rows()))

    def test_eye_cycle_return_and_reduced_motion(self):
        eye=pet_ui.Eye()
        eye.sample(False,0,False)
        for t in range(1,101):
            eye.sample(True,t/40,False)
        self.assertEqual(eye.frame,24)
        for t in range(101,190):
            eye.sample(True,t/40,False)
        self.assertEqual(eye.frame,8)
        eye.sample(False,5.2,False)
        self.assertEqual(eye.frame,0)
        eye.sample(True,6,True)
        self.assertEqual(eye.frame,16)
        eye.sample(False,7,True)
        self.assertEqual(eye.frame,0)


@unittest.skipUnless(sys.platform=="win32","Windows native drawing")
class NativePetUI(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        self.tk=tk
        self.root=tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)

    def test_docked_body_meets_the_edge_and_undocking_restores_center(self):
        from type_b import layer, peek, sprites
        w,h = sprites.W,sprites.H
        self.tk.Canvas(self.root,width=216,height=h,highlightthickness=0).pack()
        label = self.tk.Label(self.root,text="待机")
        label.pack()
        self.root.update_idletasks()
        surface = layer.Surface(self.root,label)
        stride = surface.width*4
        for side in ("left","right",None):
            frames = sprites.peek_frames(side or "right")
            samples = [frames[0],frames[peek.STEPS],sprites.peek_cast(side or "right",peek.LIFT)]
            for frame in samples:
                surface.paint(frame,True,edge=side)
                pixels = ctypes.string_at(surface.bits,h*stride)
                if side:
                    col = 0 if side=="left" else surface.width-1
                    # The face and dress must reach the edge, even above the glove.
                    self.assertGreater(sum(a>128 for a in pixels[col*4+3::stride]),120,side)
                    self.assertTrue(sprites.hit_sprite(frame,(col-surface.sprite_x,64)))
                else:
                    self.assertEqual(surface.sprite_x,(surface.width-w)//2)
                padding = bytes(stride)
                for y in range(h):
                    row = padding + frame[y*w*4:(y+1)*w*4] + padding
                    start = stride - surface.sprite_x*4
                    self.assertEqual(pixels[y*stride:(y+1)*stride],row[start:start+stride])

    def test_paint_cache_keeps_pupil_live_docked_and_focus_transparent(self):
        from type_b import layer, sprites
        tk=self.tk
        tk.Canvas(self.root,width=sprites.W,height=sprites.H,highlightthickness=0).pack()
        label=tk.Label(self.root,width=28,pady=4,text="运行中 · 1",font=("Microsoft YaHei UI",9))
        label.pack()
        self.root.update_idletasks()
        surface=layer.Surface(self.root,label)
        frame=bytes(sprites.W*sprites.H*4)
        def badge():
            return ctypes.string_at(surface.bits.value+surface.width*sprites.H*4,
                                    (surface.height-sprites.H)*surface.width*4)
        for edge in (None,"left","right"):
            surface.eye.sample(False,0,True)
            surface.paint(frame,False,"dark",edge)
            idle=badge()
            surface.eye.sample(True,1,True)
            surface.paint(frame,False,"dark",edge)
            self.assertNotEqual(idle,badge())
            self.assertGreaterEqual(surface.eye_x,0)
            self.assertLess(surface.eye_x+len(surface.tiles[0]),surface.width)
            surface.paint(frame,True,"dark",edge)
            self.assertFalse(any(badge()))

    def test_open_card_reacts_to_readings_and_edge_placement(self):
        win=self.tk.Toplevel(self.root)
        win.withdraw()
        card=pet_ui.QuotaCard(win,dict(theme="light",reduced=True))
        now=time.time()
        status=dict(five_hour=8,five_hour_reset=now+1000,weekly=63)
        self.assertTrue(card.update(pet_ui.readings(status,{},now)))
        card.draw((10,700,210,938),(0,0))
        self.assertEqual(card.pointer[0],"bottom")
        self.assertTrue(card.update(pet_ui.readings(status,dict(short_limit=100),now)))
        card.draw((0,0,200,230),(208,0))
        self.assertEqual(card.pointer[0],"left")
        self.assertEqual(sum(card.canvas.type(i)=="image" for i in card.canvas.find_all()),3)
        card.update(pet_ui.readings(dict(plan_type="pro",weekly=61),{},now))
        card.draw((600,0,800,230),(0,0))
        self.assertEqual(card.pointer[0],"right")
        self.assertEqual(len(card.rows),1)
        for en in (False,True):
            rows = pet_ui.readings(status,{},now)
            row = pet_ui.context_row({"a":{"near":True,"left":10}},{"language":"en" if en else "zh"})
            card.update(rows+(row,))
            card.draw((0,0,200,230),(208,0))
            first,second=card.canvas.find_all()[-2:]
            self.assertLess(card.canvas.bbox(first)[2],card.canvas.bbox(second)[0])
            self.assertLess(card.canvas.bbox(second)[3],card.height+card.s(6))
            row=pet_ui.context_row({"a":dict(near=True,title="很长的测试会话"*8,left=9,
                capacity=258400,used=235000,margin=9800)},{"language":"en" if en else "zh"})
            card.update(rows+(row,))
            card.draw((0,0,200,230),(208,0))
            title,value=card.canvas.find_all()[-2:]
            self.assertLess(card.canvas.bbox(title)[2],card.canvas.bbox(value)[0])
            self.assertIn("9%",card.canvas.itemcget(value,"text"))
            self.assertEqual(card.height,card.s(6+81*len(rows)+40))
