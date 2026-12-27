import unittest
from ctypes.wintypes import RECT
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from interaction_source import Attention, Question


loader = SourceFileLoader("pet_displays_test_subject", str(Path(__file__).parent / "type_b/pet.pyw"))
pet = module_from_spec(spec_from_loader(loader.name, loader))
loader.exec_module(pet)


class PetDisplays(unittest.TestCase):
    def setUp(self):
        self.dragon = pet.Dragon.__new__(pet.Dragon)
        self.dragon.surface = Mock()
        self.primary = RECT(0, 0, 1920, 1040)
        self.dragon.surface.placement.return_value = RECT(80, 90, 230, 270), self.primary
        self.dragon.interaction_pending = True
        self.dragon.tooltip = Mock()
        self.dragon.position_alert = Mock()
        self.dragon.position_quota = Mock()

    def test_poke_on_idle_click_only_and_pending_click_still_works(self):
        d = self.dragon
        d.root,d.canvas,d.caption = Mock(),Mock(),Mock()
        d.root.winfo_x.return_value = d.root.winfo_y.return_value = 0
        d.hit_targets = (d.canvas,d.caption)
        d.hide_quota,d.hover_enter,d.recover_position = Mock(),Mock(),Mock()
        d.options,d.animation = {"reduced":False},"idle"
        d.surface.last = (bytes([255])*(192*208*4),)
        d.motion = pet.motion.Motion()
        d.motion.sample("idle",0.)
        d.request_attention = Mock()
        for kind in ("pending","arrived","drag","move","hold","reduced","badge","blank","tap"):
            d.interaction_pending = kind=="pending"
            d.options["reduced"] = kind=="reduced"
            d.surface.cursor_in_sprite.return_value = (15,220) if kind=="blank" else (71,90)
            target = d.caption if kind=="badge" else d.canvas
            d.root.winfo_containing.return_value = target
            d.request_attention.side_effect = (lambda:setattr(d,"interaction_pending",True)) if kind=="arrived" else None
            press = SimpleNamespace(x_root=100,y_root=110,widget=target)
            up = SimpleNamespace(x_root=106 if kind=="move" else 102,y_root=111,widget=target)
            with patch.object(pet.time,"monotonic",side_effect=[1.,1.5 if kind=="hold" else 1.08]):
                d.begin_drag(press)
                d.drag_moved = kind=="drag"
                d.end_drag(up)
            if kind=="pending":
                d.request_attention.assert_called_once()
            self.assertEqual(d.motion.poke_start is not None,kind=="tap",kind)
        self.assertEqual(d.motion.sample("idle",1.3).poke.side,1)

    def test_drag_across_left_edge(self):
        d = self.dragon
        d.root = Mock()
        d.root.winfo_x.return_value, d.root.winfo_y.return_value = 80, 90
        d.hide_quota = Mock()
        d.begin_drag(SimpleNamespace(x_root=100, y_root=110))
        d.drag(SimpleNamespace(x_root=-210, y_root=120))
        d.surface.move.assert_called_once_with(-230, 100)
        self.assertLess(d.velocity,0)
        self.assertGreater(d.vertical,0)
        self.assertTrue(d.embedded_alert)
        d.position_alert.assert_not_called()
        d.position_quota.assert_called_once()

    def test_drag_reverses_after_a_pause_and_during_fast_motion(self):
        d = self.dragon
        d.root = Mock()
        d.root.winfo_x.return_value, d.root.winfo_y.return_value = 80, 90
        d.hide_quota = Mock()
        with patch.object(pet.time,"monotonic",side_effect=[1,1.02,2.3,2.32]):
            d.begin_drag(SimpleNamespace(x_root=100,y_root=110))
            d.drag(SimpleNamespace(x_root=60,y_root=122))
            self.assertEqual(d.direction,"left")
            d.drag(SimpleNamespace(x_root=100,y_root=122))
            self.assertEqual(d.direction,"right")
            self.assertEqual(d.vertical,0.)
            d.drag(SimpleNamespace(x_root=92,y_root=122))
            self.assertEqual(d.direction,"left")
        self.assertEqual([c.args for c in d.surface.move.call_args_list],[(40,102),(80,102),(72,102)])

    def test_menu_cycles_to_left_display(self):
        left = SimpleNamespace(device="left", work=RECT(-1280, -200, 0, 800))
        right = SimpleNamespace(device="right", work=self.primary)
        with patch.object(pet.monitors, "screens", return_value=[left, right]), patch.object(
                pet.monitors, "for_window", return_value=right):
            self.dragon.next_screen()
        self.dragon.surface.move.assert_called_once_with(-1200, -110)

    def test_disconnected_display(self):
        self.dragon.surface.placement.side_effect = [
            (RECT(-800, -100, -650, 80), self.primary),
            (RECT(0, 0, 150, 180), self.primary),
        ]
        self.dragon.recover_position()
        self.dragon.surface.move.assert_called_once_with(0, 0)

    def test_scaled_jump_lands_at_physical_origin_even_after_many_cycles(self):
        s = pet.layer.Surface.__new__(pet.layer.Surface)
        s.lift = 0
        s.jump_top = None
        pos = RECT(150,110,474,466)
        s.placement = lambda: (pos, self.primary)
        def move(x,y):
            # On a 150% Tk window, requests at 3n+1 land at 3n+2.
            pos.top = y + (y%3 == 1)
            return True
        s.move = move
        steps = [4,8,11,14,16,17,18,18,18,17,16,14,11,8,4,0]
        for top in (110, 108, 8, 0):
            pos.top = top
            for _ in range(5):
                ys = []
                for step in steps:
                    s.set_lift(step)
                    ys.append(pos.top)
                self.assertEqual(ys[-1],top)
                self.assertEqual(min(ys),max(top-18,0))
            s.set_lift(14)
            s.set_lift(0)  # drag or monitor change during flight
            self.assertEqual(pos.top, top)

    def test_scaled_right_edge_rounds_back_outside(self):
        self.dragon.surface.placement.return_value = RECT(2237, 980, 2561, 1336), RECT(0, 0, 2560, 1528)
        self.dragon.recover_position()
        moves = self.dragon.surface.move.call_args_list
        self.assertEqual([call.args for call in moves], [(2236, 980), (2235, 980)])

    def test_scaled_dock_fits_without_painting_on_neighbor_and_keeps_hit_target(self):
        s = self.dragon.surface = pet.layer.Surface.__new__(pet.layer.Surface)
        self.dragon.dock = pet.peek.Dock("right")
        s.width,s.height,s.trim_left,s.hwnd = 216,237,0,1
        s.sprite_x = s.width-pet.sprites.W+pet.layer.WALL_INSET
        work = RECT(0,0,2560,1528)
        rect = RECT(2235,501,2559,857)
        s.placement = lambda: (rect,work)
        def place(hwnd,order,x,y,width,height,flags):
            rect.left = x + (x%3==1)
            rect.right = rect.left + (324 if flags&1 else width)
            return True
        def cursor(point):
            point._obj.x,point._obj.y = 2559,597
            return True
        def window(hwnd,result):
            result._obj.left,result._obj.top = rect.left,rect.top
            result._obj.right,result._obj.bottom = rect.right,rect.bottom
            return True
        with patch.object(pet.layer.user,"SetWindowPos",side_effect=place) as move, \
             patch.object(pet.layer.user,"GetWindowRect",side_effect=window), \
             patch.object(pet.layer.user,"GetCursorPos",side_effect=cursor):
            self.dragon.recover_position()
            self.assertEqual((rect.right,s.trim_left),(2560,1))
            move.reset_mock()
            self.dragon.recover_position()
            move.assert_not_called()
            point = s.cursor_in_sprite()
            self.assertEqual(int(point[0]),181)
            self.assertTrue(pet.sprites.hit_sprite(pet.sprites.peek_frames("right")[0],point))


class EdgePeek(unittest.TestCase):
    def setUp(self):
        d = self.dragon = pet.Dragon.__new__(pet.Dragon)
        d.root, d.canvas, d.caption, d.menu, d.surface = Mock(), Mock(), Mock(), Mock(), Mock()
        d.root.winfo_x.return_value = d.root.winfo_y.return_value = 0
        d.root.winfo_containing.return_value = d.canvas
        d.hit_targets = d.canvas, d.caption
        d.menu.winfo_ismapped.return_value = False
        d.hover_enter, d.hide_quota, d.request_attention = Mock(), Mock(), Mock()
        d.tooltip = d.hover_timer = None
        d.interaction_pending = d.dragging = False
        d.animation, d.snapshot = "idle", SimpleNamespace(state="idle")
        d.options = dict(pet.prefs.DEFAULTS, roam=True)
        d.cues = pet.director.Director()
        d.art = pet.art.read()
        d.motion = pet.motion.Motion(d.art)
        d.animation_timer = None
        d.pointer_at = 0.
        d.direction = "right"
        d.read_at = float("inf")
        d.notices = SimpleNamespace(started=None, pending={}, failed=False,
                                    paint=lambda pose, pixels, *args:pixels)
        d.painter = Mock()
        d.surface.edge = d.surface.last = None
        d.surface.cursor_in_sprite.return_value = None
        self.work = RECT(-1280, -200, 0, 840)
        self.move(-800, 100)
        d.surface.move.side_effect = self.move

    def move(self, x, y):
        self.dragon.surface.placement.return_value = RECT(x, y, x+216, y+237), self.work
        return True

    def test_hide_and_restore_preserves_dock_and_suspends_paint(self):
        d=self.dragon
        dock=d.dock=pet.peek.Dock("right")
        d.options["pet_visible"]=False
        d.animate()
        d.animate()
        d.root.withdraw.assert_called_once()
        d.hide_quota.assert_called_once()
        d.surface.paint.assert_not_called()
        d.options["pet_visible"]=True
        d.animate()
        d.root.deiconify.assert_called_once()
        self.assertIs(d.dock,dock)
        self.assertEqual(d.surface.placement()[0].right,self.work.right)
        d.surface.paint.assert_called_once()

    def reminder_pet(self):
        d=self.dragon
        d.approval=bytearray(1)
        d.interaction_updates=pet.SimpleQueue()
        d.interaction_signal=d.interaction_details=d.alert=None
        d.snapshot=SimpleNamespace(state="working",active=1,outcome=None)
        d.options.update(language="zh")
        d.empty=SimpleNamespace(active=None)
        d.update_status(d.snapshot)
        return d

    def test_ignore_does_not_hide_new_question_or_repeat_after_poll(self):
        d=self.reminder_pet()
        a=Question("chat","turn","call_a",True)
        b=Question("chat","turn","call_b",True)
        current=Attention(True,("chat",),False,(a,))
        d.update_interaction(current)
        d.reminder_commands("zh")
        command=d.menu.insert_command.call_args.kwargs
        self.assertEqual(command["label"],"忽略本次提醒")
        command["command"]()
        self.assertFalse(d.interaction_pending)
        self.assertEqual(d.animation,"working")
        self.assertEqual(d.caption.configure.call_args.kwargs["text"],"运行中 · 1")
        d.update_interaction(Attention(None))
        d.update_interaction(current)
        d.reminder_commands("zh")
        self.assertFalse(d.interaction_pending)
        self.assertIsNone(d.ignore_index)
        d.update_interaction(Attention(True,("chat",),False,(a,b)))
        self.assertTrue(d.interaction_pending)
        self.assertEqual(d.interaction_details.dismissible(),b)
        d.ignore_question(b)
        self.assertFalse(d.interaction_pending)
        d.update_interaction(Attention(False))
        self.assertFalse(d.ignored_questions)

    def test_old_menu_cannot_dismiss_replacement_or_approval(self):
        d=self.reminder_pet()
        a=Question("chat","turn","call_a",True)
        b=Question("chat","new-turn","call_a",True)
        d.update_interaction(Attention(True,("chat",),False,(a,)))
        d.reminder_commands("en")
        stale=d.menu.insert_command.call_args.kwargs["command"]
        d.interaction_updates.put(Attention(True,("chat",),False,(b,)))
        stale()
        self.assertEqual(d.interaction_details.dismissible(),b)
        d.reminder_commands("zh")
        stale=d.menu.insert_command.call_args.kwargs["command"]
        for signal in (True,None):
            d.interaction_updates.put(Attention(True,(),signal,(b,)))
            stale()
            d.reminder_commands("zh")
            self.assertIsNone(d.ignore_index)
            self.assertEqual(d.approval[0],1)
            self.assertTrue(d.interaction_pending)
            self.assertFalse(d.ignored_questions)

    def test_dismissing_one_keeps_other_chat_and_later_approval(self):
        d=self.reminder_pet()
        a,b=(Question(thread,"turn","call",True) for thread in ("a","b"))
        d.update_interaction(Attention(True,("a","b"),False,(a,b)))
        d.ignore_question(a)
        self.assertTrue(d.interaction_pending)
        self.assertEqual(d.interaction_details.threads,("b",))
        d.ignore_question(b)
        self.assertFalse(d.interaction_pending)
        d.update_interaction(Attention(True,(),True,(a,b)))
        self.assertTrue(d.interaction_pending)
        self.assertEqual(d.approval[0],1)
        d.update_interaction(Attention(True,("a","b"),False,(a,b)))
        self.assertFalse(d.interaction_pending)

    def gesture(self, dx, dy):
        d = self.dragon
        rect, _ = d.surface.placement()
        start = SimpleNamespace(x_root=rect.left+32, y_root=rect.top+80, widget=d.canvas)
        end = SimpleNamespace(x_root=start.x_root+dx, y_root=start.y_root+dy, widget=d.canvas)
        d.begin_drag(start)
        d.drag(end)
        d.end_drag(end)

    def test_attachment_only_on_release_and_slide_or_pull_away(self):
        d = self.dragon
        self.move(-1300,100)
        d.recover_position()
        self.assertIsNone(d.dock)
        self.gesture(0,0)
        self.assertIsNone(d.dock)
        self.move(-800,100)
        self.gesture(-478,0)
        self.assertEqual(d.dock.side,"left")
        self.gesture(0,0)
        self.assertIsNone(d.motion.poke_start)
        self.gesture(9,70)
        rect, _ = d.surface.placement()
        self.assertEqual((rect.left,rect.top),(-1280,170))
        self.gesture(100,0)
        self.assertIsNone(d.dock)
        self.gesture(1000,0)
        self.assertEqual(d.dock.side,"right")
        self.assertEqual(d.surface.placement()[0].right,0)
        self.gesture(-90,0)
        self.assertIsNone(d.dock)

    def test_prompt_click_is_live_while_standing_notice_finishes(self):
        painter = pet.sprites.Painter()
        for casting in (False, True):
            with self.subTest(casting=casting), patch.object(pet.time, "monotonic") as clock:
                self.setUp()
                d = self.dragon
                d.painter = painter
                d.options.update(reduced=False, quiet=False, roam=False, sleep=False)
                d.notices.paint = pet.soft_notice.Notices.paint.__get__(d.notices)
                d.notices.started = 10.
                d.motion.sample("magic" if casting else "idle", 8.)
                d.interaction_pending = True
                d.animation = "idle"
                clock.return_value = 11.
                d.animate()
                self.assertTrue(d.interaction_pending)
                self.assertIsNone(d.motion.last_pose.notice)
                self.gesture(0, 0)
                d.request_attention.assert_called_once()
                self.assertEqual(d.notices.started, 10.)
                for clock.return_value in (12.99, 13., 13.19):
                    d.animate()
                    self.assertIsNone(d.motion.last_pose.notice)
                    self.assertEqual(d.motion.last_pose.action, "magic" if casting else "idle")
                self.assertIsNone(d.notices.started)
                clock.return_value = 13.2
                d.animate()
                self.assertEqual(d.motion.last_pose.notice, 0)
                self.assertEqual(d.motion.last_pose.held_orb is not None, casting)

    def test_pull_renders_full_body_before_first_interior_move(self):
        painter = pet.sprites.Painter()
        for side, left, sign in (("right", -216, -1), ("left", -1280, 1)):
            for mode in ("working", "waiting", "idle", "arriving", "reduced"):
                with self.subTest(side=side, mode=mode), patch.object(
                        pet.time, "monotonic", return_value=10.) as clock:
                    self.setUp()
                    d = self.dragon
                    self.move(left, 100)
                    d.painter = painter
                    d.options["reduced"] = mode == "reduced"
                    d.interaction_pending = mode == "waiting"
                    working = mode in ("working", "reduced")
                    if working:
                        d.animation = d.snapshot.state = "working"
                    d.dock = pet.peek.Dock(side, position=1., previous=9.96,
                                           lift=pet.peek.LIFT if working or d.interaction_pending else 0.)
                    if mode == "arriving":
                        d.cues.crossing(side, True, 9.8)
                    d.animate()
                    start = left + (170 if sign < 0 else 46)
                    def event(dx):
                        return SimpleNamespace(x_root=start+dx*sign, y_root=190, widget=d.canvas)
                    d.begin_drag(event(0))
                    d.drag(event(pet.peek.RELEASE-1))
                    self.assertIsNotNone(d.dock)
                    self.assertEqual(d.surface.placement()[0].left, left)
                    def move_inside(x, y):
                        # The native window must never move with a pre-clipped edge sprite.
                        args = d.surface.paint.call_args.args
                        self.assertEqual(args[3:], ())
                        self.assertGreater(sum(v>=128 for v in args[0][3::4]), 11000)
                        return self.move(x, y)
                    d.surface.move.side_effect = move_inside
                    d.drag(event(pet.peek.RELEASE))
                    self.assertIsNone(d.dock)
                    self.assertIsNone(d.cues.cross)
                    pose = d.motion.last_pose
                    if working:
                        self.assertEqual(pose.action, "magic")
                    elif d.interaction_pending:
                        self.assertEqual(pose.action, "pending")
                        self.assertIsNotNone(pose.held_orb)
                    else:
                        self.assertIn(pose.action, pet.motion.FLIGHT)
                    d.drag(event(280))
                    d.end_drag(event(280))
                    for age in (.03, .2, .55, .8, 1.1):
                        clock.return_value = 10 + age
                        d.animate()
                        self.assertEqual(d.surface.paint.call_args.args[3:], ())
                    self.assertEqual(d.surface.placement()[0].left, left+280*sign)

    def test_pin_survives_work_area_change(self):
        d = self.dragon
        d.dock = pet.peek.Dock("right")
        self.work = RECT(0,0,1920,1040)
        self.move(-216,-50)
        d.recover_position()
        d.surface.move.assert_called_once_with(1704,0)

    def test_approved_grips_and_rest_after_reversal(self):
        for side,x in (("left",9),("right",182)):
            frames = pet.sprites.peek_frames(side)
            self.assertEqual(len(frames),29)
            for frame in frames:
                self.assertTrue(pet.sprites.hit_sprite(frame,(x-3,113)))
                self.assertTrue(pet.sprites.hit_sprite(frame,(x+3,113)))
                self.assertFalse(pet.sprites.hit_sprite(frame,(96,0)))
            dock = pet.peek.Dock(side)
            self.assertEqual(dock.sample(0,False,False),0)
            out = [dock.sample(i*.025,True,False) for i in range(1,25)]
            self.assertEqual(out,list(range(1,25)))
            self.assertGreater(dock.sample(1.6,True,False),24)
            self.assertEqual(dock.sample(1.63,False,False),23)
            self.assertEqual(dock.sample(1.655,True,False),24)
            back = [dock.sample(1.655+i*.030,False,False) for i in range(1,25)]
            self.assertEqual(back,list(range(23,-1,-1)))
            for i in range(120):
                self.assertIs(frames[dock.sample(2.4+i*.05,False,False)], frames[0])
            self.assertEqual(dock.sample(9,True,True),24)
            self.assertEqual(dock.sample(9.1,False,True),0)

    def test_edge_work_keeps_grip_and_cycles_without_hover(self):
        for side in ("left", "right"):
            dock = pet.peek.Dock(side)
            def play(t, working=True, over=False):
                return dock.playback(t, over, working, False)[:2]
            self.assertEqual(play(0), (0, None))
            for i in range(1, 25):
                self.assertEqual(play(i*.025), (i, None))
            for i in range(1, 69):
                self.assertEqual(play(.6+i/30), (24, i))
            for i in range(201):
                self.assertEqual(play(2.9+i/25, over=i%2==0), (24, 90+i%200))
            # Finish once, fading before the hand returns. The last four
            # samples hold still before the dock can retract.
            for i in range(21):
                self.assertEqual(play(10.94+i/30, False), (24, 69+i))
            self.assertEqual(play(11.64, False, True), (24, None))
            for i in range(1, 31):
                last = play(11.64+i/30, False)
            self.assertEqual(last, (0, None))

    def test_short_edge_work_reverses_in_place(self):
        dock = pet.peek.Dock("right", position=1.)
        for i in range(12):
            dock.playback(i/30, True, True, False)
        for i in range(1, 11):
            self.assertEqual(dock.playback((11+i)/30, False, False, False)[:2], (24,11-i))
        self.assertEqual(dock.playback(22/30, True, False, False)[:2], (24,None))

    def test_edge_job_resumes_during_return(self):
        for side in ("left", "right"):
            dock = pet.peek.Dock(side, position=1.)
            def cast(t, working):
                return dock.playback(t/30, False, working, False)[1]
            for i in range(55):
                cast(i, True)
            self.assertEqual([cast(t, False) for t in range(55, 67)], list(range(69,81)))
            self.assertEqual([cast(t, True) for t in range(67,78)], list(range(79,69,-1))+[45])
            self.assertEqual(cast(78,True),46)
            self.assertEqual(cast(79,False),69)
            self.assertEqual(dock.playback(80/30,False,True,True)[:2],(24,45))
            self.assertEqual(dock.playback(81/30,False,False,True)[:2],(0,None))

    def test_both_cast_strips_align_and_decode(self):
        for side in ("left","right"):
            b = pet.sprites.peek_frames(side)[24]
            first = pet.sprites.peek_cast(side,0)
            self.assertLess(sum(abs(x-y) for x,y in zip(first,b)), 512)
            for i in range(86,90):
                self.assertEqual(pet.sprites.peek_cast(side,i),b)
            for i in range(290):
                cel = pet.sprites.peek_cast(side,i)
                self.assertEqual(len(cel),192*208*4)
                self.assertTrue(pet.sprites.hit_sprite(cel,(10 if side=="left" else 181,99)))
            with self.assertRaises(ValueError):
                pet.sprites.peek_cast(side,290)
        self.assertLessEqual(pet.sprites._clip_page.cache_info().currsize,3)

    def test_working_hover_pending_then_restore_without_roaming(self):
        d = self.dragon
        d.dock = pet.peek.Dock("left")
        d.options["reduced"] = True
        d.animation = d.snapshot.state = "working"
        d.roam = Mock()
        frames = pet.sprites.peek_frames("left")
        d.animate()
        self.assertIs(d.surface.paint.call_args.args[0],pet.sprites.peek_cast("left",45))
        d.surface.cursor_in_sprite.return_value = (10,113)
        d.tooltip = Mock()
        d.animate()
        self.assertIs(d.surface.paint.call_args.args[0],pet.sprites.peek_cast("left",45))
        d.interaction_pending = True
        d.animate()
        d.painter.frame.assert_not_called()
        self.assertEqual(d.surface.paint.call_args.args[3],"left")
        self.assertIs(d.surface.paint.call_args.args[0],pet.director.edge("left","held",24))
        d.surface.cursor_in_sprite.return_value = (185,23)
        d.tooltip = None
        d.interaction_pending = False
        d.animation = d.snapshot.state = "idle"
        d.animate()
        self.assertIs(d.surface.paint.call_args.args[0],frames[0])
        d.roam.assert_not_called()
