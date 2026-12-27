import time
import unittest
from unittest.mock import Mock, patch

from type_b import exhausted, motion, quota_service, sprites
import test_pet_displays as displays


class ExhaustionTests(unittest.TestCase):
    def setUp(self):
        self.now = time.time()
        self.live = dict(scope="a", observed=self.now, source="live", weekly=0,
                         weekly_reset=self.now+800, five_hour=0, five_hour_reset=self.now+400)
        self.rest = exhausted.Rest()

    def test_only_confirmed_zero(self):
        for changes in [dict(scope=None),dict(source="cache"),dict(error=True),
                        dict(observed=self.now-121),dict(weekly=None),dict(weekly=False),
                        dict(weekly=.01),dict(weekly_reset=self.now),dict(weekly_unlimited=True)]:
            self.rest.observe(dict(self.live, five_hour=None, **changes), self.now)
            self.assertFalse(self.rest.waiting)
        for plan, short, week in [('pro',None,0),('plus',2,0),('plus',0,4)]:
            self.rest.observe(dict(self.live,plan_type=plan,five_hour=short,weekly=week), self.now)
            self.assertTrue(self.rest.waiting)
        self.rest.observe(None,self.now)
        self.assertFalse(self.rest.waiting)

    def test_intersection_recovery_and_stale_menu(self):
        rest = self.rest
        rest.observe(self.live, self.now)
        both = rest.active
        rest.observe(dict(self.live, five_hour=98), self.now+1)
        self.assertTrue(rest.waiting)
        self.assertFalse(rest.toggle(both,self.now+1))
        self.assertTrue(rest.toggle(rest.active,self.now+1))
        rest.observe(dict(self.live,source="cache"),self.now+2)
        self.assertFalse(rest.waiting)
        rest.observe(dict(self.live,weekly=91,five_hour=82),self.now+3)
        self.assertFalse(rest.active or rest.dismissed)
        rest.observe(dict(self.live,weekly_reset=self.now+900), self.now+4)
        self.assertTrue(rest.waiting)
        rest.toggle(rest.active,self.now+4)
        rest.observe(dict(self.live,scope='b'),self.now+5)
        self.assertTrue(rest.waiting)
        rest.observe(dict(self.live,scope='b',source='cache'),self.now+801)
        self.assertTrue(rest.waiting)
        rest.observe(None,self.now+802)
        self.assertFalse(rest.active)

    def test_expired_reading_keeps_choice_only_for_the_same_empty_window(self):
        later = self.now + quota_service.TTL + 1
        for dismiss in (True, False):
            rest = exhausted.Rest()
            live = dict(self.live, five_hour=60, five_hour_reset=later+500)
            rest.observe(live, self.now)
            if dismiss:
                self.assertTrue(rest.toggle(rest.active, self.now))
            with patch.object(quota_service.time, "time", return_value=later):
                expired = quota_service._fresh(live, "a")
            self.assertIsNone(expired)
            quota_service._publish(lambda s: rest.observe(s, later), expired, scope="a")
            self.assertEqual(rest.waiting, not dismiss)
            self.assertFalse(rest.automatic)
            rest.observe(dict(live, observed=later), later)
            self.assertEqual(rest.waiting, not dismiss)
            rest.observe(dict(live, observed=later, weekly_reset=later+3600), later)
            self.assertTrue(rest.waiting)
            self.assertFalse(rest.dismissed)

    def test_queued_login_boundary_clears_dismissal_even_on_immediate_relogin(self):
        fixture = displays.EdgePeek()
        fixture.setUp()
        d = fixture.dragon
        d.empty = self.rest
        d.empty.observe(self.live, self.now)
        d.empty.toggle(d.empty.active, self.now)
        d.stop, d.bridge, d.notices = Mock(), Mock(), Mock()
        d.stop.is_set.return_value = d.bridge.refresh_requested.return_value = False
        d.shortcuts = d.published_quota = None
        d.service_updates = displays.pet.SimpleQueue()
        d.quota_updates = displays.pet.SimpleQueue()
        d.service_updates.put(None)
        d.service_updates.put(self.live)
        d.sync_quota()
        self.assertTrue(d.empty.waiting)
        d.bridge.publish.assert_called_once()

    def test_recovery_requires_all_applicable_windows(self):
        idle = motion.Pose("idle", breath=0)
        for before, after, ready in [
            ((0, 22), (100, 22), True),
            ((0, 0), (100, 0), False),
            ((0, 0), (0, 100), False),
            ((0, 54), (99, 0), False),
            ((0, 54), (99, None), False),
            ((0, 0), (100, .01), True),
            ((None, 0), (None, 100), True),
            ((2, 0), (None, 100), False),
        ]:
            with self.subTest(before=before, after=after):
                rest = exhausted.Rest()
                status = dict(self.live,plan_type="plus" if before[0] is not None else "pro")
                if before[0] is None:
                    status["five_hour_reset"] = None
                rest.observe(dict(status, five_hour=before[0], weekly=before[1]), self.now)
                rest.sample(idle, 0, False)
                rest.sample(idle, 2, False)
                updated = dict(status, five_hour=after[0], weekly=after[1])
                rest.observe(updated, self.now+1)
                self.assertEqual(rest.waiting, not ready)
                self.assertEqual(rest.automatic, ready)
                rest.sample(idle, 3, False)
                rest.observe(updated, self.now+2)
                self.assertEqual(rest.sample(idle,4,False).action,"online" if ready else "empty")
                if ready:
                    self.assertIs(rest.sample(idle,5.61,False),idle)
                    rest.observe(updated,self.now+4)
                    self.assertIs(rest.sample(idle,6,False),idle)

    def test_reset_gap_and_fresh_confirmation(self):
        idle = motion.Pose("idle")
        rest = self.rest
        rest.observe(dict(self.live,weekly=32),self.now)
        rest.sample(idle,0,False)
        t = self.now+401
        valid = dict(self.live,observed=t,five_hour=95,five_hour_reset=t+18000,weekly=32)
        for change in [dict(five_hour=None,five_hour_reset=None),dict(five_hour_reset=t),
                       dict(weekly=False),dict(weekly_reset=t),dict(source="cache"),
                       dict(error=True),dict(observed=t-121)]:
            rest.observe(dict(valid,**change),t)
            self.assertTrue(rest.waiting)
            self.assertFalse(rest.automatic)
        rest.observe(dict(valid,weekly=None,weekly_unlimited=True),t)
        self.assertTrue(rest.automatic)
        rest.observe(dict(valid,weekly=0),t+1)
        self.assertTrue(rest.waiting)
        self.assertFalse(rest.automatic)
        rest.observe(dict(valid,scope='new'),t+2)
        self.assertIs(rest.sample(idle,5,False),idle)

    def test_manual_reduced_and_interruption_do_not_replay(self):
        idle = motion.Pose("idle")
        for mode in ("manual","reduced","magic","pending","right"):
            rest = exhausted.Rest()
            rest.observe(self.live,self.now)
            rest.sample(idle,0,False)
            rest.sample(idle,3,False)
            if mode == "manual":
                rest.toggle(rest.active,self.now)
                self.assertEqual(rest.sample(idle,4,False).action,"empty")
            rest.observe(dict(self.live,weekly=80,five_hour=20),self.now+1)
            if mode == "manual":
                self.assertFalse(rest.automatic)
            elif mode == "reduced":
                self.assertIs(rest.sample(idle,4,True),idle)
            else:
                rest.sample(idle,4,False)
                job = motion.Pose(mode)
                self.assertIs(rest.sample(job,4.1,False),job)
            self.assertIs(rest.sample(idle,5.1,False),idle)

    def test_edge_recovery_follows_grip_without_changing_hit_region(self):
        for side in ("left","right"):
            rest = exhausted.Rest()
            rest.observe(self.live,self.now)
            rest.dock_stage(side,0,False)
            rest.observe(dict(self.live,five_hour=80),self.now+1)
            self.assertIsNone(rest.dock_stage(side,1,False))
            self.assertTrue(rest.waiting)
            rest.observe(dict(self.live,weekly=5,five_hour=80),self.now+2)
            self.assertEqual(rest.dock_stage(side,2,False),0)
            self.assertEqual(rest.dock_stage(side,2.41,False),3)
            self.assertEqual(rest.dock_stage(side,2.86,False),6)
            self.assertIsNone(rest.dock_stage(side,3.2,False))
            self.assertFalse(rest.automatic)
            for i,grip in enumerate(sprites.peek_frames(side)):
                for stage in range(7):
                    image = sprites.online_edge(side,i,stage)
                    self.assertEqual(image[3::4],grip[3::4])
                    self.assertNotEqual(image,grip)

    def test_playback_archive_matches_original_strips(self):
        # Check both the panel and the premultiplied desktop, including
        # every hover index. This also catches stale packs after an art edit.
        for premul in (True,False):
            for name,count in (("empty",48),("online",78)):
                original = sprites._strip_frames(f"{name}-idle.png",192,208,count,premul)
                for i,frame in enumerate(original):
                    self.assertTrue(sprites._quota_frame(name,int(premul),i)==frame,(name,i,premul))
            for side,x in (("left",0),("right",112)):
                original = sprites._strip_frames(f"empty-{side}.png",192,208,29,premul)
                strip = sprites.exhausted_frames(side,premul)
                for i,frame in enumerate(original):
                    self.assertTrue(strip[i]==frame,(side,i,premul))
                if premul:
                    patches = sprites._strip_frames(f"online-{side}.png",80,68,203,True)
                    for i,patch in enumerate(patches):
                        stage,index = divmod(i,29)
                        body = bytearray(sprites.peek_frames(side)[index])
                        sprites._stamp(body,patch,x,48,80)
                        self.assertTrue(sprites.online_edge(side,index,stage)==body,(side,i))
        self.assertLessEqual(sprites._quota_frame.cache_info().currsize,6)

    def test_resident_menu_roaming_and_dock(self):
        fixture = displays.EdgePeek()
        fixture.setUp()
        d = fixture.dragon
        d.empty = self.rest
        d.latest_quota = self.live
        d.rest_since = d.roam_after = 0
        d.excursion = None
        d.roam = Mock(return_value=('idle',0))
        d.empty_command("zh")
        d.menu.insert_command.assert_not_called()
        d.empty.observe(self.live,self.now)
        d.animate()
        d.roam.assert_not_called()
        d.empty_command("zh")
        command = d.menu.insert_command.call_args.kwargs
        self.assertEqual(command['label'],'本次恢复普通桌宠')
        command['command']()
        d.snapshot.state = 'unknown'
        d.animate()
        d.roam.assert_called_once()
        d.empty_command("zh")
        command = d.menu.insert_command.call_args.kwargs
        self.assertEqual(command['label'],'继续等额度恢复')
        command['command']()
        for side in ('left','right'):
            d.dock=displays.pet.peek.Dock(side)
            d.animate()
            self.assertIs(d.surface.paint.call_args.args[0],sprites.exhausted_frames(side)[0])
            d.interaction_pending=True
            d.options['reduced']=True
            d.animate()
            self.assertIs(d.surface.paint.call_args.args[0],displays.pet.director.edge(side,'wait',24))
            d.interaction_pending=False
        d.empty.observe(dict(self.live,weekly=80,five_hour=20),self.now)
        d.empty_command("zh")
        self.assertFalse(d.empty_menu)

    def test_resident_reset_while_weekly_is_empty(self):
        for side in (None, "left", "right"):
            with self.subTest(side=side), patch.object(displays.pet.time, "monotonic") as clock:
                fixture = displays.EdgePeek()
                fixture.setUp()
                d = fixture.dragon
                d.empty = exhausted.Rest()
                d.rest_since = d.roam_after = 0
                d.excursion = None
                d.roam = Mock(return_value=("idle",0))
                d.dock = displays.pet.peek.Dock(side) if side else None
                def tick(t):
                    clock.return_value = t
                    d.animate()
                    if side:
                        return d.surface.paint.call_args.args[0]
                    return d.painter.frame.call_args.args[0].action
                d.empty.observe(self.live,self.now)
                tick(10)
                d.empty.observe(dict(self.live,five_hour=100),self.now+1)
                self.assertEqual(tick(12), sprites.exhausted_frames(side)[0] if side else "empty")
                d.empty.observe(dict(self.live,five_hour=95,weekly=100),self.now+2)
                tick(13)
                self.assertEqual(tick(13.41), sprites.online_edge(side,0,3) if side else "online")
                d.roam.assert_not_called()
                self.assertEqual(tick(15.7), sprites.peek_frames(side)[0] if side else "idle")
                self.assertFalse(d.empty.automatic)

    def test_render_entry_hold_and_return(self):
        rest = self.rest
        rest.observe(self.live,self.now)
        idle=motion.Pose("idle",breath=20,tail=32,hair=20,wings=7)
        for action in ['magic','pending','right','left']:
            pose=motion.Pose(action)
            self.assertIs(rest.sample(pose,0,False),pose)
        painter=sprites.Painter()
        for i in range(260):
            pose=rest.sample(idle,i/30,False)
            self.assertEqual(len(painter.frame(pose)),192*208*4)
        rest.observe(dict(self.live,weekly=10,five_hour=90),self.now)
        self.assertEqual(rest.sample(idle,9,False).action,'empty')
        for i in range(6,78):
            pose = rest.sample(idle,9+(i+.1)/30,False)
            self.assertEqual(pose,motion.Pose("online",i))
            self.assertEqual(len(painter.frame(pose)),192*208*4)
        self.assertIs(rest.sample(idle,11.61,False),idle)
        self.assertEqual(exhausted.idle_pose(1),exhausted.idle_pose(7))
        self.assertEqual(exhausted.idle_pose(0,True),exhausted.idle_pose(4,True))
        for side in ('left','right'):
            for normal,empty in zip(sprites.peek_frames(side),sprites.exhausted_frames(side)):
                self.assertEqual(normal[3::4],empty[3::4])
