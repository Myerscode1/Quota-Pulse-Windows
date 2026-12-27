"""Terminal events and the resident transition paths, without a live account."""
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import Mock

from pulse_runtime import Monitor
from type_b import director, motion, peek, sprites


class TerminalEvents(unittest.TestCase):
    def test_only_finish_the_same_observed_task_once(self):
        monitor = Monitor()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"fixture.sqlite"
            with closing(sqlite3.connect(path)) as db:
                db.execute("CREATE TABLE thread_turns(thread_id,turn_id,status,started_at,rollout_ordinal)")
                db.execute("INSERT INTO thread_turns VALUES('a','1','completed',20,1)")
                db.commit()
                monitor.poll(path, 10)
                self.assertIsNone(monitor.snapshot().outcome)
                for status in ("completed","failed","interrupted"):
                    db.execute("UPDATE thread_turns SET status='inProgress'")
                    db.commit()
                    monitor.poll(path, 10)
                    db.execute("UPDATE thread_turns SET status=?", (status,))
                    db.commit()
                    monitor.poll(path, 10)
                    self.assertEqual(monitor.snapshot().outcome, None if status=="interrupted" else status)
                    self.assertNotIn("outcome",monitor.snapshot().public())
                    monitor.poll(path,10)
                    self.assertIsNone(monitor.snapshot().outcome)
                monitor.reset({"a":"superseded"})
                monitor.poll(path,10)
                self.assertIsNone(monitor.snapshot().outcome)
                monitor.reset({"a":"1"})
                db.execute("UPDATE thread_turns SET status='failed'")
                db.execute("INSERT INTO thread_turns VALUES('b','2','inProgress',26,1)")
                db.commit()
                monitor.poll(path,10)
                self.assertEqual(monitor.snapshot().state,"working")
                self.assertIsNone(monitor.snapshot().outcome)

    def test_full_feed_ignores_stale_and_duplicate_results(self):
        m = Monitor()
        m.reset({"a":"2"},full=True)
        for turn,expected in (("1",None),("2","failed"),("2",None)):
            m.event(dict(method="turn/completed",params=dict(threadId="a",turn=dict(id=turn,status="failed"))))
            self.assertEqual(m.snapshot().outcome,expected)

    def test_latest_target_after_waking(self):
        clock = motion.Motion()
        clock.sample("sleep",0)
        self.assertIsNotNone(clock.sample("magic",5).drowsy)
        self.assertIsNotNone(clock.sample("pending",5.5).drowsy)
        self.assertEqual(clock.sample("pending",7).notice,0)
        self.assertIsNone(clock.sample("pending",8).drowsy)


@unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
class Cues(unittest.TestCase):
    def setUp(self):
        self.c = director.Director()
        self.d = peek.Dock("right", position=1., previous=0.)
        self.notices = SimpleNamespace(pending={}, started=None, failed=False)

    def render(self, t, job=False, wait=False, reduced=False, blocked=False):
        return self.c.docked(self.d,t,False,job,wait,reduced,self.notices,blocked,0)[0]

    def test_no_short_or_replaced_result(self):
        self.c.finish("completed",0,None,motion.Pose("magic",cast=14))
        self.assertIsNone(self.c.result)
        self.c.finish("completed",1,None,motion.magic_pose(2))
        self.assertIsNone(self.c.standing(1.1,False,False,False,False))
        self.assertIsNone(self.c.standing(1.14,True,False,False,False))
        self.assertIsNone(self.c.result)
        self.assertFalse(self.c.reset_body)

    def test_standing_question_protects_the_original_cast_hands(self):
        p = sprites.Painter()
        for target in ("magic", "idle"):
            m = motion.Motion(eye_seed=34)
            m.sample("idle",0.)
            m.sample("magic",.5)
            m.sample("magic",1.8)
            for i in range(80):
                wait = m.sample("pending",2+i/30)
                self.assertIsNotNone(wait.held_orb)
                live = motion.Pose("magic",orb=wait.held_orb,breath=wait.held_orb%64)
                palm = slice(112*192*4,139*192*4)
                self.assertEqual(p.frame(wait)[palm],p.frame(live)[palm])
            for j in range(24):
                pose = m.sample(target,5+j/30)
                self.assertEqual(pose.nod,j)
                orb = (wait.held_orb+j*16//30)%128
                self.assertEqual(p.frame(pose)[palm],
                                 p.frame(motion.Pose("magic",orb=orb,breath=orb%64))[palm])
            resumed = m.sample(target,5.8)
            self.assertIsNone(resumed.cast)
            if target == "idle":
                self.assertEqual(resumed.release,0)
            else:
                self.assertEqual(resumed.orb,(wait.held_orb+12)%128)

    def test_jump_and_sigh_return_once(self):
        for status,kind,count in [("completed","success",293),("failed","failure",240)]:
            self.c.finish(status,0,None,motion.magic_pose(2))
            def draw(t):
                return self.c.standing(t+director.GRACE,False,False,False,False)
            self.assertIs(draw(0),sprites.clip("result-"+kind,0,count))
            if kind=="success":
                deadlines,lifts = director.celebration()
                self.assertEqual(len(deadlines),count)
                draw((deadlines[lifts.index(max(lifts))]-1)/1000)
                self.assertEqual(self.c.lift,round(max(lifts)))
            self.assertIsNone(draw(10))
            self.assertEqual(self.c.lift,0)
            self.assertTrue(self.c.reset_body)
            self.assertIsNone(self.c.result)

    def test_failure_keeps_the_idle_plume_through_the_sigh(self):
        painter = sprites.Painter()
        def tip(frame):
            return b"".join(frame[(y*192+160)*4:(y*192+190)*4] for y in range(155,184))
        def idle(t):
            return tip(painter.frame(motion.Pose("idle", breath=0, tail=t)))
        approved = {idle(i) for i in range(motion.TAIL_FRAMES)}
        def point(plume):
            solid = [i for i,a in enumerate(plume[3::4]) if a >= 128]
            return max(i % 30 for i in solid), min(solid) // 30
        def check_step(prev, curr):
            self.assertLessEqual(max(abs(x-y) for x,y in zip(point(prev), point(curr))), 1)

        previous = idle(0)
        poses = set()
        for i in range(240):
            plume = tip(sprites.clip("result-failure", i, 240))
            self.assertTrue(plume in approved, i)
            check_step(previous, plume)
            if i in (0, 239):
                self.assertTrue(plume == idle(0), i)
            poses.add(plume)
            previous = plume
        self.assertGreater(len(poses), 5)
        # Every possible live orb phase must carry through the grace period.
        self.c.finish("failed", 0, None, motion.magic_pose(2))
        for tick in range(motion.ORB_FRAMES):
            pose = motion.Pose("magic", breath=tick % motion.MAGIC_BREATH_FRAMES, orb=tick)
            previous = tip(painter.frame(pose))
            for i in range(25):
                pixels = self.c.standing(director.GRACE+i/30, False, False, False, False, pose=pose)
                plume = tip(pixels)
                if i == 0:
                    self.assertTrue(plume == previous, tick)
                check_step(previous, plume)
                previous = plume
            self.assertTrue(previous == idle(0), tick)

    def test_gold_exact_end_and_block(self):
        self.d.lift = peek.LIFT
        n = self.notices
        n.pending = {"daily": 1000}
        def begin(wall,clock):
            n.started,n.pending = clock,{}
        n.begin = Mock(side_effect=begin)
        self.render(100,True,blocked=True)
        n.begin.assert_not_called()
        self.render(101,True)
        self.assertIs(self.render(101+104/30,True),director.edge("right","gold",104))
        self.assertIs(self.render(101+105/30,True),sprites.peek_cast("right",45))
        self.assertIsNone(n.started)
        n.begin.assert_called_once()

    def test_edge_result_and_release_without_second_ball(self):
        for status,kind in (("completed","success"),("failed","failure")):
            self.d.lift = peek.LIFT
            self.c.finish(status,0,self.d,None)
            self.assertIs(self.render(.2),director.edge("right",kind,0))
            self.assertIs(self.render(4),sprites.peek_frames("right")[24])
            self.assertIsNone(self.d.release)
            self.assertEqual(self.d.lift,0)

    def test_resume_after_dim_never_cuts_to_a_charged_orb(self):
        for result,age in (("completed",1.1),("failed",.95)):
            cue = director.Director()
            cue.finish(result,0,None,motion.magic_pose(2))
            cue.standing(3,True,False,False,False)
            self.assertTrue(cue.reset_body)
            self.d = peek.Dock("right",position=1.,lift=peek.LIFT)
            self.c.finish(result,0,self.d,None)
            self.render(.2+age-1/30)
            self.assertIs(self.render(.2+age,True),sprites.peek_cast("right",peek.FADE+6))
            self.assertEqual(self.d.lift,0)

    def test_new_work_during_jump_waits_for_contact(self):
        deadlines,lifts = director.celebration()
        self.c.finish("completed",0,None,motion.magic_pose(2))
        peak = director.GRACE + (deadlines[lifts.index(max(lifts))]-1)/1000
        self.c.standing(peak,False,False,False,False)
        self.assertIsNotNone(self.c.standing(peak+.03,True,False,False,False))
        self.assertGreater(self.c.lift,0)
        self.c.standing(peak+.4,True,False,False,False)
        self.assertEqual(self.c.lift,0)
        self.assertIsNone(self.c.standing(peak+.5,True,False,False,False))
        self.assertTrue(self.c.reset_body)

    def test_prompt_keeps_jump_height_and_landing(self):
        self.c.finish("completed", 0, None, motion.magic_pose(2))
        deadlines, lifts = director.celebration()
        peak = director.GRACE + (deadlines[lifts.index(max(lifts))]-1)/1000
        self.c.standing(peak, False, False, False, False)
        heights = [self.c.lift]
        for i in range(1, 26):
            frame = self.c.standing(peak+i/30, True, True, False, False)
            if frame is None:
                break
            self.assertTrue(self.c.landing_prompt)
            heights.append(self.c.lift)
        self.assertGreater(len(heights), 9)
        # The jump uses 30/40 ms cels. Compare at identical wall times.
        reference = director.Director()
        reference.finish("completed", 0, None, motion.magic_pose(2))
        for i, height in enumerate(heights):
            reference.standing(peak+i/30, False, False, False, False)
            self.assertEqual(height, reference.lift)
        self.assertEqual(heights[-3:], [0,0,0])
        self.assertIsNone(self.c.result)
        self.assertTrue(self.c.reset_body)
        wait = motion.Motion()
        wait.sample("idle", peak+i/30)
        wait.early_bubble = self.c.landing_prompt
        for j in range(32):
            t = peak+(i+j)/30
            pose = wait.sample("pending", t)
            self.assertEqual(pose.notice+pose.bubble, motion.bubble_index(t-self.c.landing_prompt))
            self.assertEqual(pose.notice, min(j, motion.NOTICE_HOLD))

    def test_edge_gold_has_a_separate_exclamation_dot_on_both_flashes(self):
        for side, x in (("left", 69), ("right", 117)):
            # The white stroke and dot are separated by the amber interior,
            # including the reduced-motion cel. A glowing star fills the gap.
            for i in (35, 44, 51, 61, 71):
                frame = director.edge(side, "gold", i)
                def rgb(y):
                    start = (y*sprites.W+x)*4
                    return frame[start:start+3]
                self.assertGreater(min(rgb(107)), 215)
                self.assertLess(rgb(115)[0], 60)  # blue channel of BGRA
                self.assertGreater(rgb(115)[2], 155)
                self.assertGreater(min(rgb(118)), 215)

    def test_edge_prompt_has_upright_orbit_and_clickable_open_center(self):
        for side,x in (("left",113),("right",31)):
            for kind in ("wait","held"):
                for i in (24,48,72,96):
                    frame = director.edge(side,kind,i)
                    def alpha(u,v):
                        return frame[((v+10)*sprites.W+x+u)*4+3]
                    self.assertGreater(alpha(19,41),200)  # pearl under the hook
                    self.assertGreater(alpha(22,23),200)
                    self.assertTrue(0 < alpha(21,14) < 12)  # no solid backdrop
                last = director.edge(side,kind,140)
                self.assertEqual(last[((14+10)*sprites.W+x+21)*4+3],0)

    def test_edge_wait_follows_complete_warning_and_six_hold_frames(self):
        for side in ("left", "right"):
            self.c = director.Director()
            self.d = peek.Dock(side, position=1., lift=peek.LIFT)
            self.notices.started = 0.
            for i in range(105):
                frame = self.render(i/30, job=i<51, wait=i>=51)
                self.assertIs(frame, director.edge(side, "gold", i))
                self.assertIsNone(self.c.question)
            for i in range(105,111):
                self.render(i/30, wait=True)
                self.assertIsNone(self.c.question)
                self.assertEqual(self.d.lift, peek.LIFT)
            self.assertIsNone(self.notices.started)
            self.assertIs(self.render(111/30, wait=True), director.edge(side, "held", 0))
            self.assertIs(self.render(112/30, wait=True), director.edge(side, "held", 1))

    def test_early_response_does_not_replay_a_queued_question(self):
        for resolved in (60, 108):
            self.c = director.Director()
            self.d = peek.Dock("left", position=1., lift=peek.LIFT)
            self.notices.started = 0.
            for i in range(130):
                pending = 51 <= i < resolved
                frame = self.render(i/30, job=not pending, wait=pending)
                if i < 105:
                    self.assertIs(frame, director.edge("left", "gold", i))
                self.assertIsNone(self.c.question)
                self.assertIsNone(self.c.answer)
            self.assertIs(self.render(5, wait=True), director.edge("left", "held", 0))

    def test_work_question_keeps_ball_through_nod(self):
        self.d.lift = peek.LIFT
        for i,index in [(0,0),(24,24),(119,119),(120,24)]:
            self.assertIs(self.render(i/30,wait=True),director.edge("right","held",index))
        self.assertIs(self.render(5,True),director.edge("right","held",120))
        self.assertIs(self.render(5.7,True),sprites.peek_cast("right",peek.LIFT))
        self.assertIsNone(self.c.question)
        self.assertEqual(self.d.lift,peek.LIFT)
        self.assertIsNone(self.d.release)

    def test_idle_question_does_not_create_ball(self):
        self.assertIs(self.render(0,wait=True),director.edge("right","wait",0))
        self.assertIs(self.render(1,wait=True),director.edge("right","wait",30))
        self.assertEqual(self.d.lift,0)

    def test_held_question_releases_only_when_returning_to_idle(self):
        self.d.lift = peek.LIFT
        self.render(0,wait=True)
        self.render(1,False)
        self.assertIsNone(self.d.release)
        self.assertIs(self.render(1.7,False),sprites.peek_cast("right",peek.FADE))

    def test_handoff_keeps_a_visible_grip(self):
        for side in ("left","right"):
            for incoming in (True,False):
                self.c.crossing(side,incoming,0)
                for i in range(24):
                    frame = self.c.travel(i/30,False,False)
                    self.assertGreater(sum(a>128 for a in frame[3::4]),35)
                self.assertIsNone(self.c.travel(.8,False,False))
