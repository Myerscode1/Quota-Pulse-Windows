import sys
import unittest
from hashlib import sha256
from itertools import groupby

from type_b import motion, sprites


class MotionTests(unittest.TestCase):
    def test_poke_winks_once_without_a_second_blink_or_hover(self):
        for dx,side in ((-25,1),(0,1),(25,-1)):
            m = motion.Motion(eye_seed=34)
            m.sample("idle",0)
            m.poke(.1,dx,.09)
            poses = [m.sample("idle",.1+i/60,cursor=(dx,8),quota_visible=i>=24)
                     for i in range(80)]
            act = [q.poke for q in poses if q.poke]
            self.assertEqual(len(act),62)
            self.assertTrue(all(p.side==side for p in act))
            self.assertEqual([k for k,_ in groupby(p.face for p in act)],
                             [*range(motion.POKE_FRAMES+1),0])
            self.assertEqual(act[14],motion.PokePose(7,side,1.,.14,45))
            self.assertEqual(act[24].face,7)
            self.assertEqual(act[42].recoil,0)
            self.assertGreaterEqual(act[42].settle(.25).face,act[42].face)
            self.assertFalse(any(q.frame or q.hover or q.pet for q in poses))
            self.assertIsNone(poses[-1].poke)
            self.assertIsNotNone(poses[-1].tracking)

    def test_poke_does_not_queue_or_interrupt_petting_or_priority_states(self):
        m = motion.Motion()
        m.sample("idle",0)
        m.poke(1,-20,.4)
        self.assertIsNone(m.sample("idle",1.2).poke)
        for i,x in enumerate([-20,-10,0,10,20,10,0]):
            q = m.sample("idle",2+i/30,cursor=(x,-36))
        self.assertTrue(q.pet)
        m.poke(2.3,20)
        self.assertIsNone(m.sample("idle",2.4).poke)
        for action in ("pending","magic","left","right","sleep","drowsy","idle"):
            m = motion.Motion()
            m.sample("idle",0)
            m.poke(.1,-20)
            m.sample("idle",.28)
            m.poke(.29,20)
            old = m.sample("idle",.3)
            self.assertEqual(old.poke.side,1)
            q = m.sample("idle" if action=="drowsy" else action,.32,reduced=action=="idle",
                         sleep_in=8.1 if action=="drowsy" else None)
            self.assertIsNone(q.poke)
            self.assertIsNone(m.poke_start)
            if action in ("pending","magic","left","right"):
                self.assertEqual(q.source,old)

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_poke_holds_the_feet_and_moves_away_from_the_click(self):
        preview,native = sprites.Painter(False),sprites.Painter()
        for i in range(motion.BREATH_FRAMES):
            m = motion.Motion(eye_seed=34)
            m.sample("idle",0)
            q = m.sample("idle",i*.6)._replace(breath=i,frame=0,gaze=0)
            base = preview.frame(q)
            self.assertTrue(sprites.hit_sprite(base,(71,90)))
            self.assertFalse(sprites.hit_sprite(base,(0,0)))
            side = -1 if i%2 else 1
            # The closed eye is a thin lash while the other iris stays visible.
            for direction in (-1,1):
                still = preview.frame(q._replace(stance=None,poke=motion.PokePose(7,direction,0.,0.)))
                left,right = [sum(still[4*(y*192+x)+2]<163 for y in range(75,88)
                                  for x in range(start,start+8)) for start in (78,107)]
                self.assertGreater((right-left)*direction,10)
            bent = q._replace(poke=motion.PokePose(7,side,1.,.14,45))
            body = preview.frame(bent)
            self.assertTrue(body[3::4]==native.frame(bent)[3::4],i)
            self.assertTrue(body[180*768:]==base[180*768:],i)
            self.assertGreater(sprites.bounds(body,threshold=6)[1],0)
            def crown(pixels):
                alpha = pixels[3:64*768:4]
                return sum((x%192)*a for x,a in enumerate(alpha))/sum(alpha)
            self.assertGreater(side*(crown(body)-crown(base)),4)

    def test_head_stroke_requires_a_continuous_return_pass_in_the_hair(self):
        path = [*range(-20,21,4),*range(16,-21,-4)]
        for xs,y,dt in ((path[:11],-36,1/30),([2,-2]*45,-36,1/30),
                        (path,0,1/30),(path,-36,.2),(path[:11]+[None]+path[11:],-36,1/30)):
            m = motion.Motion()
            for i,x in enumerate(xs):
                cursor = (x,y) if x is not None else None
                self.assertIsNone(m.sample("idle",i*dt,cursor=cursor).pet)

    def test_petting_blushes_with_open_eyes_and_nuzzles_once_in_either_direction(self):
        for side in (-1,1):
            m = motion.Motion(eye_seed=34)
            path = [-20]*36+list(range(-20,21,4))+list(range(16,-21,-4))+[-20]*110
            poses = [m.sample("idle",i/30,cursor=(x*side,-36)) for i,x in enumerate(path)]
            self.assertEqual([k for k,_ in groupby(bool(q.pet) for q in poses)],[False,True,False])
            act = [q.pet for q in poses if q.pet]
            self.assertEqual((act[0].lid,act[-1].lid),(0,0))
            self.assertEqual(max(p.blush for p in act),8)
            # A shy chin tuck leads the nuzzle and holds through the blush.
            self.assertLess(max(range(len(act)),key=lambda i:act[i].dip),
                            max(range(len(act)),key=lambda i:abs(act[i].lean)))
            self.assertTrue(all(p.dip>1 for p in act if p.blush==8))
            self.assertLessEqual(max(p.lean*side for p in act),.14)
            self.assertEqual({p.lid for p in act},{0})
            self.assertEqual([k for k,_ in groupby(p.blush for p in act)],
                             [*range(9),*range(7,-1,-1)])
            self.assertTrue(all(q.tracking is None for q in poses if q.pet and q.pet.blush==8))
            self.assertEqual([v for v,_ in groupby(p.lean*side>0 for p in act if p.lean)],[False,True])
            self.assertGreater(len({q.breath for q in poses if q.pet}),10)

    def test_petting_finishes_an_existing_blink_before_blushing(self):
        for frame,lid in ((1,4),(2,7)):
            stroke = motion.HeadStroke()
            pose = motion.Pose('idle',frame=frame)
            stroke.sample(pose,0,(-16,-36))
            stroke.sample(pose,.1,(8,-36))
            act = [stroke.sample(pose,.2+i/30,(-10,-36)).pet for i in range(30)]
            self.assertEqual(act[0].lid,lid)
            self.assertTrue(all(a.lid>=b.lid for a,b in zip(act,act[1:])))
            self.assertEqual((act[-1].lid,act[-1].blush),(0,8))
            self.assertFalse(any(p.lid and p.blush for p in act))

    def test_petting_absorbs_quota_tilt_and_yields_to_other_actions(self):
        for popup in (0,17):
            m = motion.Motion(eye_seed=34)
            path = [*range(-20,21,4),*range(16,-21,-4)]+[-20]*75
            poses = [m.sample("idle",i/30,cursor=(x,-36),quota_visible=i>=popup)
                     for i,x in enumerate(path)]
            self.assertTrue(poses[13].pet)
            self.assertEqual(bool(poses[13].hover),not popup)
            self.assertFalse(any(q.hover for q in poses[24:]))
        for action in ("pending","magic","left","right","sleep","drowsy","idle"):
            m = motion.Motion()
            for i,x in enumerate(path[:32]):
                old = m.sample("idle",i/30,cursor=(x,-36))
            self.assertEqual(old.pet.blush,8)
            q = m.sample("idle" if action=="drowsy" else action,32/30,reduced=action=="idle",
                         sleep_in=8.1 if action=="drowsy" else None)
            self.assertIsNone(q.pet)
            self.assertIsNone(m.head_stroke.active)
            if action in ("left","right","pending","magic"):
                self.assertEqual(q.source,old)

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_petting_expression_follows_breath_without_moving_the_body(self):
        p,native = sprites.Painter(False),sprites.Painter()
        for i in range(motion.BREATH_FRAMES):
            q = motion.Pose("idle",breath=i,hair=i,tail=i)
            base = p.frame(q)
            calm = p.frame(q._replace(pet=motion.PetPose(0,0,0,0)))
            self.assertTrue(calm==base)
            flushed = p.frame(q._replace(pet=motion.PetPose(0,8,0,0)))
            # Both open eyes receive highlights and both cheeks warm up.
            for x in (80,106):
                for top,bottom in ((75,83),(83,90)):
                    self.assertTrue(any(calm[k:k+32]!=flushed[k:k+32]
                                        for k in range(top*768+x*4,bottom*768,768)),i)
            self.assertTrue(any(calm[k:k+40]!=flushed[k:k+40]
                                for k in range(88*768+91*4,95*768,768)),i)
            self.assertTrue(flushed[3::4]==base[3::4],i)
            self.assertTrue(flushed[:70*768]==base[:70*768])
            self.assertTrue(flushed[96*768:]==base[96*768:])
            bent = q._replace(pet=motion.PetPose(0,8,1 if i%2 else -1,1.85))
            frame = p.frame(bent)
            self.assertTrue(frame[3::4]==native.frame(bent)[3::4],i)
            self.assertGreater(sprites.bounds(frame,threshold=6)[1],0)
            self.assertTrue(frame[102*768:]==base[102*768:],i)

    def test_quota_hover_reacts_once_with_an_offset_blink_tilt_and_tip(self):
        for side in (-1,1):
            m,baseline = motion.Motion(eye_seed=34),motion.Motion(eye_seed=34)
            poses = []
            for i in range(145):
                t,point = i/30,(side*31,-8)
                p = m.sample("idle",t,cursor=point,quota_visible=i>=12)
                base = baseline.sample("idle",t,cursor=point)
                if i<12 or i>=75:
                    self.assertEqual(p,base)
                self.assertEqual(p._replace(frame=base.frame,hover=None),base)
                poses.append(p)
            self.assertEqual([v for v,_ in groupby(p.frame for p in poses[12:65])],[0,1,2,1,0])
            tilt = [p.hover.tilt*side if p.hover else 0 for p in poses]
            tips = [p.hover.tip if p.hover else 0 for p in poses]
            self.assertGreater(tilt.index(max(tilt)),next(i for i,p in enumerate(poses) if p.frame==2))
            self.assertGreater(tips.index(8),tilt.index(36))
            self.assertEqual(min(tilt),0)
            self.assertEqual(set(tips),{0,*motion.HOVER_TIPS})
            self.assertLessEqual(max(abs(a-b) for a,b in zip(tips,tips[1:])),1)
            self.assertTrue(all(p.hover is None for p in poses[75:]))

    def test_quota_hover_avoids_a_second_blink_and_recovers_on_exit(self):
        m = motion.Motion(eye_seed=34)
        m.sample("idle",0)
        self.assertEqual(m.sample("idle",3.78).frame,2)
        poses = [m.sample("idle",3.99+i/30,quota_visible=True) for i in range(20)]
        self.assertFalse(any(q.frame for q in poses))
        self.assertTrue(poses[-1].hover)
        tilt = [m.sample("idle",4.66+i/30).hover for i in range(15)]
        self.assertTrue(tilt[0])
        self.assertIsNone(tilt[-1])
        self.assertIsNone(m.quota_hover)
        self.assertTrue(m.sample("idle",5.25,quota_visible=True).hover is None)
        self.assertIsNotNone(m.sample("idle",5.65,quota_visible=True).hover)
        # Leaving while the lashes are down should still reopen the eyes.
        m = motion.Motion()
        seq = [m.sample("idle",i/30,quota_visible=i<6) for i in range(18)]
        self.assertEqual([v for v,_ in groupby(q.frame for q in seq)],[0,1,2,1,0])
        self.assertIsNone(seq[-1].hover)

    def test_quota_hover_yields_to_other_states_and_reduced_motion(self):
        for action in ("pending","magic","left","right","sleep","drowsy","idle"):
            m = motion.Motion()
            for i in range(20):
                old = m.sample("idle",i/30,quota_visible=True,cursor=(32,-9))
            self.assertTrue(old.hover.tilt and old.hover.tip)
            q = m.sample("idle" if action=="drowsy" else action,.67,reduced=action=="idle",
                         quota_visible=True,sleep_in=8.1 if action=="drowsy" else None)
            self.assertIsNone(q.hover)
            self.assertIsNone(m.quota_hover)
            if action in ("left","right","pending","magic"):
                self.assertEqual(q.source,old)

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_quota_hover_moves_only_the_head_and_plume(self):
        p,native = sprites.Painter(False),sprites.Painter()
        m = motion.Motion(eye_seed=34)
        for i in range(motion.TAIL_FRAMES):
            q = m.sample("idle",i/12)
            side = 1 if i%2 else -1
            q = q._replace(tracking=motion.CursorLook(3*side,-1,20*side,-5))
            base = p.frame(q)
            bent = q._replace(hover=motion.HoverPose(36*side,8))
            frame = p.frame(bent)
            self.assertTrue(frame[3::4]==native.frame(bent)[3::4],i)
            self.assertGreater(sprites.bounds(frame,threshold=6)[1],0)
            self.assertTrue(frame[:92*768]!=base[:92*768])
            if q.stance is None:
                self.assertTrue(frame[102*768:154*768]==base[102*768:154*768])
                self.assertTrue(frame[154*768:194*768]!=base[154*768:194*768])
                for y in range(154,194):
                    region = slice(y*768,y*768+148*4)
                    self.assertTrue(frame[region]==base[region])
            self.assertTrue(frame[198*768:]==base[198*768:])

    def test_cursor_eyes_lead_the_head_and_ignore_flybys(self):
        m = motion.Motion(eye_seed=34)
        for i,point in enumerate(((300,0),(90,-20),(-320,0),None)):
            self.assertIsNone(m.sample("idle",i/30,cursor=point).tracking)
        poses = [m.sample("idle",.2+i/30,cursor=(120,0)) for i in range(24)]
        self.assertTrue(any(q.tracking and q.tracking.x and not q.tracking.yaw for q in poses))
        self.assertEqual(poses[-1].tracking,motion.CursorLook(3,0,motion.TURN_STEPS,0))
        shift = [m.sample("idle",1+i/30,cursor=(-120,0)).tracking for i in range(24)]
        self.assertTrue(any(q.x<0<q.yaw for q in shift))
        self.assertTrue(all(abs(a.yaw-b.yaw)<=6 for a,b in zip(shift,shift[1:])))
        self.assertEqual(shift[-1].yaw,-motion.TURN_STEPS)
        self.assertIsNotNone(m.sample("idle",1.8).tracking)
        for i in range(1,22):
            self.assertIsNone(m.sample("idle",1.8+i/30).drowsy)
        self.assertIsNone(m.last_pose.tracking)

    def test_cursor_nearby_tracks_both_axes_and_rests_when_parked(self):
        for x,y in ((0,120),(0,-120),(85,-85),(-100,70)):
            m = motion.Motion(eye_seed=34)
            looks = [m.sample("idle",i/30,cursor=(x,y+i%2)).tracking for i in range(140)]
            p = looks[24]
            self.assertTrue(p.y*y>0 and p.pitch*y>0)
            self.assertTrue((p.x*x>0 and p.yaw*x>0) if x else p.x==p.yaw==0)
            self.assertTrue(all(q is None for q in looks[112:]))
            for i in range(15):
                q = m.sample("idle",5+i/30,cursor=(x,-y))
            self.assertLess(q.tracking.y*y,0)

    def test_cursor_preserves_live_idle_clocks_and_interrupts(self):
        m,other = motion.Motion(eye_seed=34),motion.Motion(eye_seed=34)
        blinks,stances = set(),set()
        for i in range(16*30):
            point = (125,40 if i%60<30 else -40)
            q = m.sample("idle",i/30,cursor=point)
            ref = other.sample("idle",i/30)
            self.assertEqual(q._replace(tracking=None,gaze=ref.gaze),ref)
            if q.tracking:
                blinks.add(q.frame)
                stances.add(q.stance)
                self.assertEqual(q.gaze,0)
        self.assertEqual(blinks,{0,1,2})
        self.assertIn(motion.SHIFT_STEPS,stances)
        for action in ("left","right","pending","magic","sleep","idle","drowsy"):
            m = motion.Motion()
            for i in range(25):
                old = m.sample("idle",i/30,cursor=(110,50))
            self.assertIsNotNone(old.tracking)
            q = m.sample("idle" if action=="drowsy" else action,1,action=="idle",
                         cursor=(110,50),sleep_in=7 if action=="drowsy" else None)
            self.assertIsNone(q.tracking)
            self.assertIsNone(m.cursor_motion)
            if action in ("left","right","pending","magic"):
                self.assertEqual(q.source,old)

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_cursor_painter_keeps_the_neck_and_feet_anchored(self):
        native,preview = sprites.Painter(),sprites.Painter(False)
        m = motion.Motion(eye_seed=34)
        for i in range(48):
            base = m.sample("idle",i/12)._replace(frame=0,gaze=0)
            rest = preview.frame(base)
            for x,y in ((3,0),(-3,0),(0,2),(0,-2),(2,1)):
                eyes = motion.CursorLook(x,y,0,0)
                glance = preview.frame(base._replace(tracking=eyes))
                self.assertTrue(rest!=glance)
                self.assertTrue(rest[3::4]==glance[3::4])
                self.assertTrue(rest[:73*768]==glance[:73*768])
                self.assertTrue(rest[91*768:]==glance[91*768:])
                q = base._replace(tracking=motion.CursorLook(x,y,round(x*20/3),y*10))
                frame = preview.frame(q)
                self.assertTrue(frame[102*768:]==rest[102*768:])
                self.assertTrue(frame[3::4]==native.frame(q)[3::4])
                self.assertGreater(sprites.bounds(frame,threshold=6)[1],0)
        for frame in (1,2):
            p = base._replace(frame=frame)
            self.assertTrue(preview.frame(p)==preview.frame(p._replace(tracking=eyes)))

    def test_nod_uses_current_destination_and_hands_off_to_live_clocks(self):
        for target in ("idle","magic"):
            m = motion.Motion(eye_seed=34)
            m.sample("pending",0)
            waiting = m.sample("pending",9)
            other = "idle" if target=="magic" else "magic"
            first = m.sample(other,10)
            self.assertEqual(m.next_delay(first,10.01),24)
            for i in range(24):
                action = other if i<12 else target
                p = m.sample(action,10+i/30)
                self.assertEqual((p.action,p.nod,p.source),(action,i,waiting))
            handoff = m.sample(target,10.8)
            self.assertIsNone(handoff.nod)
            if target == "magic":
                self.assertEqual(handoff.cast,0)
                self.assertEqual(m.sample(target,11.2).cast,12)
                self.assertEqual(m.sample(target,11.6),motion.magic_pose(.8))
            else:
                self.assertEqual(handoff,motion.Pose("idle",breath=0,hair=0,tail=0))
                self.assertEqual(m.sample(target,11.3).breath,6)

    def test_nod_preemption_and_delayed_frames(self):
        for action in ("pending","left","sleep","idle","magic"):
            m = motion.Motion()
            m.sample("pending",0)
            m.sample("pending",4)
            m.sample("idle",5)
            self.assertEqual(m.sample("magic",5.3).nod,9)
            after = m.sample(action,5.31,reduced=action in ("idle","magic"))
            self.assertEqual(after.action,action)
            self.assertIsNone(after.nod)
            self.assertIsNone(after.source)
            if action=="pending":
                self.assertEqual(after.notice,0)
                self.assertEqual(m.sample("pending",6.31).notice,24)
        m = motion.Motion()
        m.sample("pending",0)
        m.sample("pending",2)
        m.sample("magic",3)
        self.assertEqual(m.sample("magic",5).orb,6)

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_nod_keeps_pose_and_planted_foot_while_question_fades(self):
        for painter in (sprites.Painter(),sprites.Painter(False)):
            for t in (.1,.5,2.6,3.75,6,9,12.5):
                m = motion.Motion(eye_seed=34)
                m.sample("pending",0)
                old = m.sample("pending",t)
                n = motion.NOD_FRAMES+motion.nod_lead(old)
                frames = [painter.frame(m.sample("magic",t+.01+i/30)) for i in range(n+1)]
                self.assertTrue(frames[0]==painter.frame(old))
                self.assertTrue(frames[-1]==frames[-2])
                self.assertTrue(frames[-1]==painter.frame(motion.Pose("idle",breath=0,hair=0,tail=0)))
                def foot(b):
                    return b"".join(b[(y*192+82)*4:(y*192+96)*4] for y in range(182,204))
                self.assertTrue(all(foot(b)==foot(frames[-1]) for b in frames))
                # The portrait has isolated alpha-1 antialias samples here
                # even on its unmodified idle cel.
                opacity = [sum(a for y in range(4,58)
                               for a in b[(y*192+151)*4+3:(y*192+188)*4:4] if a>1)
                           for b in frames]
                self.assertEqual(opacity,sorted(opacity,reverse=True))
                self.assertTrue(opacity[0]>opacity[8]>opacity[15]>0)
                self.assertEqual(max(opacity[16:]),0)
                def crown(b):
                    return min(y for y in range(20) if max(b[y*768+3:(y+1)*768:4])>127)
                self.assertGreater(crown(frames[-14]),crown(frames[-1])+2)

    def test_wait_body_staggers_and_stops_on_interrupt(self):
        m = motion.Motion(eye_seed=34)
        m.sample("pending",0)
        def body(p):
            return p.grip,p.wings,p.tail,p.stance
        self.assertEqual(body(m.sample("pending",.79)),(None,)*4)
        cycle = [body(m.sample("pending",.8+i/12)) for i in range(288)]
        self.assertEqual([next(i for i,p in enumerate(cycle) if p[k] is not None)
                          for k in range(4)],[3,9,15,75])
        self.assertEqual([s for s,_ in groupby(p[3] for p in cycle)],
                         [None,*range(1,42),None])
        self.assertEqual(body(m.sample("pending",.8+24*50+8)),cycle[96])
        for action in ("idle","magic","left","sleep","pending"):
            m = motion.Motion()
            m.sample("pending",0)
            self.assertEqual(m.sample("pending",9).stance,21)
            after = m.sample(action,9.01,reduced=action=="pending")
            if action in ("idle","magic"):
                self.assertEqual((after.action,after.nod,after.source.stance),(action,0,21))
                self.assertIsNone(m.sample(action,9.81).stance)
            else:
                self.assertEqual(after,motion.Motion().sample(action,0,reduced=action=="pending"))

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_wait_gestures_are_local_and_return_to_the_held_drawing(self):
        p = sprites.Painter(False)
        pose = motion.Pose("pending",notice=24,frame=2,bubble=7)
        still = p.frame(pose)
        for part,n,peak in (("grip",42,15),("wings",60,22),("tail",96,18)):
            for i in (0,n-1):
                self.assertTrue(p.frame(pose._replace(**{part:i}))==still)
            moved = p.frame(pose._replace(**{part:peak}))
            self.assertTrue(moved[:94*192*4]==still[:94*192*4])
            self.assertTrue(moved!=still)
        def span(pixels,y):
            xs = [i for i,a in enumerate(pixels[y*768+3:(y+1)*768:4]) if a>127]
            return max(xs)-min(xs)
        folded = p.frame(pose._replace(wings=22))
        self.assertTrue(5<=span(still,125)-span(folded,125)<=10)
        tips = [max((i%78,i//78) for i,a in enumerate(tile[3::4]) if a>127)[1]
                for tile in p.wait_tails]
        self.assertTrue(4<=max(tips)-min(tips)<=8)
        def cuff_spacing(tile):
            # Dark outside seams on the two white sleeves.
            def edge(x):
                return min(range(x,x+9),key=lambda u:tile[(62*16+u)*4+2])
            return edge(41)-edge(12)
        self.assertLess(cuff_spacing(p.wait_grip[15]),cuff_spacing(p.wait_grip[0]))

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_wait_shift_keeps_support_foot_and_question_in_place(self):
        p = sprites.Painter()
        m = motion.Motion(eye_seed=34)
        m.sample("pending",0)
        def shoe(frame):
            return b"".join(frame[(192*y+82)*4:(192*y+96)*4] for y in range(182,204))
        reference = shoe(p.original["idle"][0])
        for i in range(288):
            pose = m.sample("pending",.8+i/12)
            frame = p.frame(pose)
            self.assertEqual(shoe(frame),reference,i)
            patch = p.bubbles[24+pose.bubble]
            for y in range(56):
                start = ((4+y)*192+150)*4
                self.assertEqual(frame[start:start+38*4],patch[(y*48+10)*4:(y+1)*48*4])

    def test_waiting_looks_between_blinks_without_restarting_the_bubble(self):
        for seed in (0,34,79):
            m = motion.Motion(eye_seed=seed)
            poses = [m.sample("pending",i/30) for i in range(24+30*60)]
            self.assertTrue(all(not (p.frame or p.gaze) for p in poses[:84]))
            self.assertTrue(all(not (p.frame and p.gaze) for p in poses))
            self.assertEqual([p.bubble for p in poses[24:]],
                             [(i*12//30)%48 for i in range(1800)])
            looks = [s for s,_ in groupby(p.gaze for p in poses)]
            self.assertEqual(looks,[0]+[1,2,3,2,1,0]*4)
            lids = [s for s,_ in groupby(p.frame for p in poses)]
            self.assertIn(lids.count(3),range(12,15))
            self.assertEqual(lids,[0]+[1,2,3,2,1,0]*lids.count(3))
            self.assertGreater(sum(not (p.frame or p.gaze) for p in poses),.87*len(poses))

    def test_waiting_eyes_interrupt_and_skip_missed_ticks(self):
        for t in (3.75,6.0):
            m = motion.Motion(eye_seed=34)
            m.sample("pending",0)
            p = m.sample("pending",t)
            self.assertEqual((p.frame,p.gaze),(3,0) if t<4 else (0,3))
            self.assertEqual(m.sample("pending",t+.01,True),motion.Pose("pending"))
            skipped = m.sample("pending",60.8)
            self.assertEqual((skipped.frame,skipped.gaze),(0,0))
            self.assertEqual(m.sample("magic",61).source,skipped)
            again = m.sample("pending",61.1)
            self.assertEqual((again.notice,again.frame,again.gaze),(0,0,0))

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_waiting_eyes_track_the_face_and_look_up_right(self):
        for p in (sprites.Painter(),sprites.Painter(False)):
            base = motion.Pose("pending",notice=24,bubble=19)
            still = p.frame(base)
            looks = [p.frame(base._replace(gaze=i)) for i in range(4)]
            for x,y in ((74,81),(101,76)):
                # Track the dark part of each iris inside the open eyelids.
                centres = []
                for image in looks:
                    points = [(j,k,max(0,202-image[(192*k+j)*4+2]))
                              for k in range(y,y+6) for j in range(x,x+11)]
                    centres.append(tuple(sum(pt[d]*pt[2] for pt in points)/sum(pt[2] for pt in points)
                                         for d in (0,1)))
                for a,b in zip(centres,centres[1:]):
                    self.assertGreater(b[0],a[0])
                    self.assertLess(b[1],a[1])
            for pose in [base._replace(frame=i) for i in (1,2,3)]+[base._replace(gaze=i) for i in (1,2,3)]:
                eyes = p.frame(pose)
                self.assertTrue(eyes != still)
                restored = bytearray(eyes)
                for y in range(67,93):
                    band = slice(4*(y*192+60),4*(y*192+126))
                    restored[band] = still[band]
                self.assertTrue(restored==still)
                for level in (1,2,3):
                    moving = pose._replace(compression=level)
                    expected = p._transform(eyes,moving)
                    region = slice(66*192*4,97*192*4)
                    self.assertTrue(p.frame(moving)[region]==expected[region])

    def test_notice_is_immediate_runs_once_and_yields_to_live_intent(self):
        for action in ("magic","idle","left","sleep"):
            m = motion.Motion()
            before = m.sample(action,0)
            m.trigger("warn")
            first = m.sample("pending",.01)
            self.assertEqual((first.action,first.notice,first.event),("pending",0,""))
            self.assertEqual(first.source, before if before.breath is not None else None)
            self.assertEqual(m.next_delay(first,.02),24)
            self.assertEqual([m.sample("pending",.01+i/30).notice for i in range(25)],list(range(25)))
            self.assertIsNone(m.last_pose.source)
            self.assertEqual(m.sample("pending",501).notice,24)
            result = m.sample(action,501.01)
            self.assertEqual(result.action,action)
            self.assertEqual(result.nod,0 if action in ("idle","magic") else None)
            m.sample("pending",502)
            m.sample("pending",502.3)
            result = m.sample(action,502.31)
            self.assertEqual(result.action,action)
            self.assertEqual(result.nod,0 if action in ("idle","magic") else None)

    def test_notice_reduced_does_not_replay_or_queue_old_events(self):
        m = motion.Motion()
        m.sample("magic",0)
        m.sample("pending",2)
        m.trigger("recharge")
        reduced = m.sample("pending",2.1,True)
        self.assertEqual(reduced.action,"pending")
        self.assertIsNotNone(reduced.held_orb)
        resumed = m.sample("pending",2.11)
        self.assertEqual((resumed.source,resumed.notice),(None,24))
        self.assertEqual(m.sample("idle",2.12).event,"")

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_notice_chin_stays_on_collar_without_a_second_bright_edge(self):
        p = sprites.Painter(False)
        for action in ("idle","magic"):
            m = motion.Motion()
            m.sample(action,0)
            m.sample("pending",2)
            for i in range(4,25):
                pixels = p.frame(m.sample("pending",2+i/30))
                # At the centre of the choker the jaw should meet the
                # shadow directly, with no strip of old skin below it.
                for x in range(94,99):
                    reds = [pixels[(y*192+x)*4+2] for y in range(94,101)]
                    edge = next(y for y,v in enumerate(reds) if v < 190)
                    self.assertIn(edge+94,(96,97,98,99),(action,i,x,reds))
                    self.assertLess(max(reds[edge+1:]),230,(action,i,x,reds))

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_notice_keeps_live_entrance_and_single_settled_face(self):
        for painter in (sprites.Painter(),sprites.Painter(False)):
            held = painter.frame(motion.Pose("pending",notice=24))
            for previous,t in (("idle",2.8),("idle",3.78),("idle",11.3),("magic",2.3),
                               ("cast",.05),("cast",.74),("release",.15),("release",.93)):
                m = motion.Motion(eye_seed=34)
                if previous in ("cast","release"):
                    m.sample("idle" if previous=="cast" else "magic",0)
                    previous = "magic" if previous=="cast" else "idle"
                m.sample(previous,1)
                old = m.sample(previous,1+t)
                base = sprites._with_bubble(bytearray(painter.frame(old)),painter.bubbles[0])
                frames = [painter.frame(m.sample("pending",1.01+t+i/30))
                          for i in [*range(25),80]]
                self.assertTrue(frames[0]==base)
                if old.action=="magic" and (old.cast is None or old.cast>=motion.ORB_CAST_START):
                    self.assertNotEqual(frames[24],held)
                    self.assertIsNotNone(m.last_pose.held_orb)
                else:
                    self.assertTrue(frames[24]==held)
                self.assertGreater(len(set(frames[:25])),20)
                for i,pixels in enumerate(frames):
                    # The ribbon fades in while the white dragon raises her eyes.
                    self.assertGreater(pixels[(27*192+162)*4+3],20 if i<4 else 200)
                    self.assertLess(max(pixels[3:192*4:4]),10)
            # Look up with the eyes, without lifting the head off the collar.
            def crown(pixels):
                # Exclude both horns and measure the crest, not a cropped centroid.
                points = [(x,y) for y in range(13) for x in range(68,112)
                          if pixels[(y*192+x)*4+3] > 80]
                return sum(x for x,y in points)/len(points),min(y for x,y in points)
            start,tilted,end = [crown(frames[i]) for i in (4,18,24)]
            for frame in frames[4:25]:
                self.assertLessEqual(abs(crown(frame)[1]-start[1]),1)
            self.assertLess(tilted[0],start[0]-6)
            self.assertGreater(end[0],tilted[0]+1)

    def test_bubble_enters_once_then_floats_independently_of_body(self):
        m = motion.Motion()
        entrance = [m.sample("pending",2+i/30) for i in range(24)]
        self.assertEqual([(p.notice,p.bubble) for p in entrance],[(i,0) for i in range(24)])
        held = [m.sample("pending",2.8+i/12) for i in range(97)]
        self.assertEqual([p.bubble for p in held],[i%48 for i in range(97)])
        self.assertEqual({p.notice for p in held},{24})
        self.assertEqual(m.sample("pending",102.8).bubble,0)
        self.assertEqual(m.sample("pending",103,True),motion.Pose("pending"))
        self.assertEqual(m.sample("pending",103.1).notice,24)
        self.assertIsNone(m.sample("idle",103.2).notice)
        self.assertEqual(m.sample("pending",103.3).notice,0)

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_bubble_keeps_original_hit_target_and_protects_the_horn(self):
        raw = sprites.frames("pending",False)[0]
        target = [(192*y+x)*4+3 for y in range(7,58) for x in range(140,186)
                  if raw[(192*y+x)*4+3] >= 5]
        self.assertGreater(len(target),1400)
        for painter in (sprites.Painter(),sprites.Painter(False)):
            m = motion.Motion()
            m.sample("idle",0)
            m.sample("idle",11.3)
            poses = [m.sample("pending",12+i/30) for i in range(24)]
            poses += [m.sample("pending",12.8+i/12) for i in range(48)]
            poses.append(m.sample("pending",17,True))
            for pose in poses:
                b = painter.frame(pose)
                self.assertTrue(all(b[k] for k in target),pose)
                if pose.notice is None or pose.notice>=5:
                    self.assertGreater(b[(192*27+162)*4+3],200)  # hook
                    self.assertGreater(b[(192*45+159)*4+3],200)  # separate pearl
                if pose.notice is None or pose.notice>=24:
                    self.assertLess(b[(192*18+161)*4+3],12)  # hollow, still clickable
                self.assertEqual(b[(192*5+185)*4+3],0)
                if pose.notice is not None and pose.notice < 24:
                    body = painter._notice_body(pose.source,pose.notice)
                    for y in range(10,57):
                        for x in range(135,146):
                            k = (192*y+x)*4
                            if body[k+3] > 100:
                                self.assertEqual(b[k:k+4],body[k:k+4])
            self.assertEqual(painter.frame(poses[-1]),painter.original["pending"][0])

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_bubble_size_rebound_float_and_seam(self):
        tiles = sprites.Painter(False).bubbles
        self.assertEqual(len(tiles),72)
        # The thin orbit spans almost its full width even during the pop.
        # Measure the visible area through the rise and settle instead.
        coverage = [sum(tile[3::4]) for tile in tiles]
        self.assertTrue(all(a<b for a,b in zip(coverage[:10],coverage[1:11])))
        self.assertGreater(coverage[11],coverage[24]*1.08)
        self.assertEqual(coverage[19],coverage[24])
        widths,centers = [],[]
        for tile in tiles[24:]:
            alpha = tile[3::4]
            points = [(i%48,i//48) for i,a in enumerate(alpha) if a>127]
            xs,ys = zip(*points)
            widths.append(max(xs)-min(xs)+1)
            centers.append(sum(ys)/len(ys))
        self.assertTrue(all(42<=v<=44 for v in widths))
        self.assertTrue(2 < max(centers)-min(centers) < 3.5)
        self.assertLess(max(abs(a-b) for a,b in zip(centers,centers[1:]+centers[:1])),.45)

    def test_idle_breath_runs_under_blinks_and_resets_after_interruptions(self):
        m = motion.Motion()
        poses = [m.sample("idle", ms/1000) for ms in range(0, 4000, motion.INTERVAL)]
        self.assertEqual({p.breath for p in poses}, set(range(48)))
        self.assertTrue(all(p.compression == p.lift == p.lean == 0 for p in poses))
        self.assertEqual(m.sample("idle", 4).breath, poses[0].breath)
        self.assertEqual(m.sample("idle", 4.25, reduced=True), motion.Pose("idle"))
        self.assertIsNone(m.sample("pending", 4.5).breath)
        self.assertEqual(m.sample("idle", 5).nod,0)
        self.assertEqual(m.sample("idle", 5+32/30),poses[0])
        self.assertIsNone(m.sample("right", 6.2).breath)
        self.assertIsNone(m.sample("idle", 7).breath)  # landing
        self.assertIsNotNone(m.sample("idle", 7.3).breath)

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_breathing_atlas_keeps_feet_planted_and_blinks_registered(self):
        desktop, preview = sprites.Painter(), sprites.Painter(False)
        poses = [motion.Pose("idle", breath=i) for i in range(motion.BREATH_FRAMES)]
        self.assertEqual(len(set(map(preview.frame, poses))), len(poses))
        stride = sprites.W * 4
        for pose in poses:
            base = preview.frame(pose)
            self.assertEqual(base[149*stride:], preview.original["idle"][0][149*stride:])
            x,y,w,h = sprites.bounds(base, threshold=8)
            self.assertTrue(x > 0 and y > 0 and x+w < sprites.W and y+h < sprites.H)
            for frame in range(3):
                blink = pose._replace(frame=frame)
                pixels = preview.frame(blink)
                self.assertEqual(pixels[3::4], base[3::4])
                self.assertEqual(desktop.frame(blink)[3::4], base[3::4])
                self.assertEqual(pixels[:66*stride], base[:66*stride])
                self.assertEqual(pixels[90*stride:], base[90*stride:])
                if frame:
                    self.assertNotEqual(pixels, base)

    def test_idle_blinks_and_glances_at_irregular_intervals(self):
        m = motion.Motion(eye_seed=34)
        frames = [m.sample("idle", ms/1000) for ms in range(0, 120000, motion.INTERVAL)]
        self.assertTrue(all(not (p.frame and p.gaze) for p in frames))
        lids = [k for k,_ in groupby(p.frame for p in frames)]
        self.assertEqual(lids, [0]+[1,2,1,0]*lids.count(2))
        starts = [i for i,p in enumerate(frames) if p.frame and not frames[i-1].frame]
        gaps = [(b-a)*motion.INTERVAL for a,b in zip(starts, starts[1:])]
        self.assertTrue(any(200 < gap < 500 for gap in gaps))  # double blink
        self.assertTrue(any(gap > 5500 for gap in gaps))
        looks = [k for k,_ in groupby(p.gaze for p in frames)]
        self.assertEqual(set(looks), {-2,-1,0,1,2})
        self.assertTrue(all(abs(a-b)==1 for a,b in zip(looks,looks[1:])))
        self.assertLess(sum(bool(p.gaze) for p in frames), len(frames)*.15)

    def test_skipping_ticks_does_not_replay_eyes_or_change_breathing(self):
        dense, sparse = motion.Motion(eye_seed=4), motion.Motion(eye_seed=4)
        other = motion.Motion(eye_seed=42)
        varied = False
        for i in range(2100):
            t = i*.033
            pose = dense.sample("idle", t)
            alternate = other.sample("idle", t)
            self.assertEqual(pose.breath, alternate.breath)
            varied |= pose != alternate
            if i % 59 == 0:
                self.assertEqual(sparse.sample("idle", t), pose)
        self.assertTrue(varied)

    def test_idle_eyes_yield_immediately_and_restart_neutral(self):
        for t in (2.8, 3.78):  # side glance and blink for this track
            for action in ("magic", "pending", "left", "right", "idle"):
                m = motion.Motion(eye_seed=34)
                m.sample("idle", 0)
                before = m.sample("idle", t)
                self.assertTrue(before.frame or before.gaze)
                pose = m.sample(action, t+.01, reduced=action=="idle")
                self.assertEqual((pose.action, pose.frame, pose.gaze), (action, 0, 0))
                if action == "magic":
                    self.assertEqual((pose.source,pose.cast), (before,0))
                elif action == "pending":
                    self.assertEqual((pose.source,pose.notice), (before,0))
                elif action == "idle":
                    self.assertEqual(pose, motion.Pose("idle"))
                else:
                    self.assertEqual((pose.takeoff,pose.source),(0,before))
                if action != "idle":
                    m.sample("idle", 5)
                    pose = m.sample("idle",5.5)
                    if action == "magic":
                        self.assertEqual(pose.release,15)
                        self.assertEqual((pose.breath,pose.tail,pose.hair),(6,6,6))
                        self.assertEqual(m.sample("idle",6),motion.Pose(
                            "idle",breath=12,tail=12,hair=12,wings=0))
                    elif action == "pending":
                        self.assertEqual(pose.nod,15)
                        self.assertEqual(m.sample("idle",5+32/30),motion.Pose(
                            "idle",breath=0,tail=0,hair=0))
                    else:
                        self.assertEqual((pose.touchdown,pose.frame,pose.gaze),(15,1,0))
                        self.assertEqual(m.sample("idle",5.8),motion.Pose("idle",breath=9,tail=9,hair=9))

    def test_hair_follows_two_breaths_and_slows_during_sleep(self):
        m = motion.Motion(eye_seed=34)
        poses = [m.sample("idle", ms/1000) for ms in range(0,8000,motion.INTERVAL)]
        self.assertEqual([i for i,_ in groupby(p.hair for p in poses)], list(range(96)))
        self.assertTrue(all(p.hair % 48 == p.breath for p in poses))
        self.assertEqual(m.sample("idle", 8).hair, 0)
        self.assertEqual(m.sample("idle", 800.5).hair, 6)
        self.assertIsNone(m.sample("idle", 801, reduced=True).hair)
        for i, action in enumerate(("left", "right", "pending", "magic", "sleep")):
            t = 802 + 3*i
            self.assertEqual(m.sample(action, t).hair,0 if action=="sleep" else None)
            start = m.sample("idle", t+1)
            if action in motion.FLIGHT:
                self.assertIsNone(start.hair)
            extra = 32/30 if action=="pending" else 0
            if action=="sleep":
                self.assertEqual(m.sample("idle",t+3).hair,6)
            else:
                self.assertEqual(m.sample("idle", t+1.5+extra).hair, 6)

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_hair_stays_registered_through_blinks_and_glances(self):
        desktop, preview = sprites.Painter(), sprites.Painter(False)
        # Tight limits around the crown, temples and shoulder curls.
        regions = [(77,0,117,24), (38,58,56,79), (141,71,157,89),
                   (32,89,57,116), (139,89,160,116)]
        coverage = [[] for _ in regions]
        for i in range(96):
            pose = motion.Pose("idle", hair=i, breath=i%48, tail=i)
            neutral = preview.frame(pose)
            for frame,gaze in ((0,0), (1,0), (2,0), (0,(-2,2)[i%2])):
                current = pose._replace(frame=frame, gaze=gaze)
                base = preview.frame(current._replace(hair=None))
                pixels = preview.frame(current)
                self.assertEqual(pixels[3::4], desktop.frame(current)[3::4])
                restored = bytearray(pixels)
                for n,(left,top,right,bottom) in enumerate(regions):
                    lock = bytearray()
                    for y in range(top,bottom):
                        band = slice(4*(192*y+left),4*(192*y+right))
                        self.assertEqual(pixels[band], neutral[band])
                        restored[band] = base[band]
                        if not frame and not gaze:
                            lock.extend(pixels[band][3::4])
                    if lock:
                        coverage[n].append(lock)
                self.assertTrue(restored == base, (i,frame,gaze))
        for masks in coverage:
            # Motion remains visible between matching head poses. Check the
            # wrap as well as interior ticks for abrupt silhouette changes.
            def delta(a,b):
                return sum(abs(x-y) for x,y in zip(a,b))
            self.assertGreater(max(map(delta, masks[:48], masks[48:])), 10*255)
            self.assertLess(max(delta(a,masks[i-1]) for i,a in enumerate(masks)), 12*255)

    def test_idle_wings_rest_between_stretches_and_yield_to_other_actions(self):
        clock = motion.Motion(eye_seed=34)
        poses = [clock.sample("idle", ms/1000) for ms in range(0, 16000, motion.INTERVAL)]
        order = [i for i,_ in groupby(p.wings for p in poses)]
        self.assertEqual(order, [None, *range(48), None, *range(48,96), None])
        self.assertIsNone(clock.sample("idle", 16).wings)
        self.assertEqual(clock.sample("idle", 1602.5).wings, 18)
        for action in ("idle", "left", "right", "pending", "magic", "sleep"):
            clock = motion.Motion()
            clock.sample("idle", 0)
            self.assertEqual(clock.sample("idle", 2.75).wings, 21)
            interrupt = clock.sample(action, 2.78, reduced=action=="idle")
            self.assertIsNone(interrupt.wings)
            if action in ("magic","pending","left","right"):
                self.assertEqual(interrupt.source.wings,21)
            else:
                self.assertIsNone(interrupt.source)
            if action != "idle":
                self.assertIsNone(clock.sample("idle", 4).wings)
                if action=="sleep":
                    self.assertIn(clock.sample("idle",5.1).wings,range(18,23))
                    self.assertIsNone(clock.sample("idle",6).wings)
                    self.assertIsNone(clock.sample("idle",8).wings)
                    self.assertEqual(clock.sample("idle",15).wings,48)
                else:
                    self.assertEqual(clock.sample("idle",4.5).wings,12 if action in motion.FLIGHT else None)
                if action in motion.FLIGHT:
                    self.assertIsNone(clock.sample("idle",4.8).wings)

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_stretches_preserve_the_resting_outline_and_other_idle_layers(self):
        desktop, preview = sprites.Painter(), sprites.Painter(False)
        clock = motion.Motion(eye_seed=34)
        clock.sample("idle", 0)
        spans = []
        for i in range(192):
            # Measure each wing relative to the body, before the stance
            # carries both wings over the supporting leg.
            pose = clock.sample("idle", (i+.25)/12)._replace(stance=None)
            pixels = preview.frame(pose)
            self.assertEqual(pixels[3::4], desktop.frame(pose)[3::4])
            base = preview.frame(pose._replace(wings=None))
            if pose.wings is None or pose.wings % 48 in (0,47):
                self.assertTrue(pixels == base, i)
            else:
                # Including the hair behind the moving leading edge. Keep
                # the eyes, hands, dress, feet and tail exactly registered.
                restored = bytearray(pixels)
                for left,right in ((19,59),(132,170)):
                    for y in range(97,139):
                        area = slice(4*(y*192+left),4*(y*192+right))
                        restored[area] = base[area]
                self.assertTrue(restored == base, i)
            alpha = pixels[94*192*4+3:140*192*4:4]
            columns = [x for x in range(192) if max(alpha[x::192]) >= 128]
            spans.append((columns[0],columns[-1]))
        for axis in zip(*spans):
            self.assertEqual(max(axis[:96])-min(axis[:96]), 7)
            self.assertEqual(max(axis[96:])-min(axis[96:]), 4)
            self.assertLessEqual(max(abs(a-axis[i-1]) for i,a in enumerate(axis)), 1)

    def test_stance_waits_for_folded_wings_and_yields_to_interruptions(self):
        clock = motion.Motion(eye_seed=34)
        poses = [clock.sample("idle",ms/1000) for ms in range(0,32000,motion.INTERVAL)]
        self.assertEqual([i for i,_ in groupby(p.stance for p in poses)],
                         [None,*range(1,42),None])
        held = [p for p in poses if p.stance == 21]
        self.assertTrue(all(p.wings is None for p in poses if p.stance not in (None,21)))
        self.assertEqual({p.wings for p in held}, {None,*range(48,96)})
        self.assertEqual({p.breath for p in held}, set(range(48)))
        self.assertEqual({p.frame for p in held}, {0,1,2})
        self.assertEqual(clock.sample("idle", 32*60+8).stance, 21)
        for action in ("left", "right", "magic", "pending", "sleep", "idle"):
            m = motion.Motion()
            m.sample("idle",0)
            self.assertEqual(m.sample("idle",8).stance, 21)
            self.assertIsNone(m.sample(action,8.05,reduced=action=="idle").stance)
            if action != "idle":
                m.sample("idle",9)
                self.assertIsNone(m.sample("idle",10).stance)

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_stance_support_foot_and_body_balance_across_all_layers(self):
        desktop, preview = sprites.Painter(), sprites.Painter(False)
        clock = motion.Motion(eye_seed=34)
        clock.sample("idle",0)
        def support(frame):
            return b"".join(frame[4*(192*y+82):4*(192*y+96)] for y in range(182,204))
        def head_center(frame):
            row = frame[4*192*62+3:4*192*63:4]
            return sum(x*a for x,a in enumerate(row))/sum(row)
        planted = support(preview.original["idle"][0])
        shifts, foot = [], []
        for tick in range(72,185):
            pose = clock.sample("idle",(tick+.1)/12)
            frame = preview.frame(pose)
            self.assertEqual(frame[3::4], desktop.frame(pose)[3::4])
            self.assertEqual(support(frame), planted)
            x,y,w,h = sprites.bounds(frame, threshold=8)
            self.assertTrue(x>0 and y>0 and x+w<192 and y+h<208)
            neutral = preview.frame(pose._replace(stance=None))
            shifts.append(head_center(frame)-head_center(neutral))
            foot.append(max(y for y in range(185,205)
                            if max(frame[4*(192*y+96)+3:4*(192*y+113):4])>127))
        self.assertEqual((shifts[0],shifts[-1]), (0,0))
        self.assertTrue(-6 < min(shifts) < -4)
        self.assertLess(max(abs(a-b) for a,b in zip(shifts,shifts[1:])), .65)
        self.assertEqual(shifts[-6:], sorted(shifts[-6:]))
        self.assertEqual((foot[0],foot[-1]), (200,200))
        self.assertLess(min(foot), foot[36])  # Lift before placing the free toe.

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_casting_from_second_stance_returns_to_center_once(self):
        painter = sprites.Painter()
        for t in (2.8,3.78,7.1,8.1,11.3,14.5):
            clock = motion.Motion(eye_seed=34)
            clock.sample("idle",0)
            source = clock.sample("idle",t)
            first = clock.sample("magic",t+.01)
            self.assertEqual(painter.frame(first),painter.frame(source))
            mid = clock.sample("magic",t+.01+clock.duration/2)
            self.assertEqual(mid.cast,12)
            self.assertNotEqual(painter.frame(mid),painter.frame(source))
            final = clock.sample("magic",t+.81)
            self.assertIsNone(final.source)
            self.assertIsNone(final.stance)
            self.assertEqual(painter.frame(final),painter.frame(motion.magic_pose(.8)))

    def test_release_clock_rejoins_idle_and_skips_missed_drawings(self):
        clock = motion.Motion(eye_seed=32)
        clock.sample("magic",0)
        poses = [clock.sample("idle",1+i/30) for i in range(30)]
        self.assertEqual([p.release for p in poses],list(range(30)))
        self.assertEqual(clock.next_delay(poses[0],1.006),28)
        self.assertTrue(all(p.action=="idle" and p.cast is None for p in poses))
        idle = motion.Motion(eye_seed=33)
        idle.sample("idle",1)
        self.assertEqual(clock.sample("idle",2),idle.sample("idle",2))
        clock.sample("magic",3)
        clock.sample("magic",4)
        clock.sample("idle",4.2)
        self.assertEqual(clock.sample("idle",4.8).release,18)
        late = clock.sample("magic",6)
        self.assertEqual(late.cast,0)
        self.assertIsNone(late.source.release)

    def test_release_yields_to_attention_drag_sleep_and_reduced_motion(self):
        for action in ("pending","left","right","sleep","idle","magic"):
            m = motion.Motion()
            m.sample("magic",0)
            m.sample("idle",2)
            self.assertEqual(m.sample("idle",2.04).release,1)
            p = m.sample(action,2.06,reduced=action in ("idle","magic"))
            self.assertEqual(p.action,action)
            if action == "pending":
                self.assertEqual((p.notice,p.source.release),(0,1))
            else:
                self.assertIsNone(p.source)
            self.assertIsNone(p.release)
            if action in ("idle","magic"):
                self.assertEqual(p,motion.Pose(action))
                self.assertIsNone(m.sample(action,2.2).release)

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_release_can_reverse_twice_on_the_same_visible_frame(self):
        painter = sprites.Painter()
        for i in (0,4,9,17,24,29):
            m = motion.Motion()
            source = m.sample("magic",0)
            m.sample("idle",1)
            t = 1+i/30
            first = m.sample("idle",t)
            resume = m.sample("magic",t+.001)
            self.assertEqual(resume.release,i)
            self.assertEqual(painter.frame(resume),painter.frame(first))
            halfway = m.sample("magic",m.changed+m.duration/2)
            stop = m.sample("idle",m.previous+.001)
            self.assertEqual(stop.source,source)
            self.assertEqual(painter.frame(halfway),painter.frame(stop))
            again = m.sample("magic",m.previous+.001)
            self.assertEqual(again.source,source)
            final = m.sample("magic",m.changed+m.duration+.001)
            self.assertEqual((final.orb,final.source,final.release),(source.orb,None,None))

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_release_preserves_active_pose_then_extinguishes_and_joins_live_idle(self):
        desktop,preview = sprites.Painter(),sprites.Painter(False)
        rest = motion.Pose("idle",breath=11,hair=11,tail=11)
        for tick in range(128):
            source = motion.magic_pose(.8+tick/16)._replace(frame=tick%3)
            start = motion.Pose("idle",source=source,release=0)
            self.assertEqual(desktop.frame(start),desktop.frame(source))
            self.assertEqual(preview.frame(start),preview.frame(source))
            end = start._replace(release=29)
            self.assertEqual(desktop.frame(end),desktop.frame(rest))
            self.assertEqual(preview.frame(end),preview.frame(rest))
        for tick in (0,27,53,64,92,114):
            source = motion.magic_pose(.8+tick/16)
            light = []
            for i in range(30):
                pose = motion.Pose("idle",source=source,release=i)
                f = preview.frame(pose)
                self.assertEqual(f[3::4],desktop.frame(pose)[3::4])
                x,y,w,h = sprites.bounds(f)
                self.assertEqual(y+h,201)
                # Count lavender light around the original orb.
                light.append(sum(f[j]-f[j+1]>57 for row in range(102,127)
                                 for j in range((row*192+82)*4,(row*192+110)*4,4)))
            self.assertGreater(light[8],330)
            self.assertTrue(0<light[17]<light[8]//2)
            self.assertLess(light[21],60)
            self.assertEqual(max(light[25:]),0)

    def test_cast_clock_skips_missed_drawings_and_never_replays_while_working(self):
        clock = motion.Motion()
        clock.sample("idle",0)
        poses = [clock.sample("magic",1+i/30) for i in range(24)]
        self.assertEqual([p.cast for p in poses],list(range(24)))
        for t in (.8,.85,1.6,2.4,12):
            self.assertEqual(clock.sample("magic",1+t),motion.magic_pose(t))
        clock.sample("idle",20)
        clock.sample("magic",21)
        self.assertEqual(clock.sample("magic",21.51).cast,15)
        self.assertIsNone(clock.sample("idle",23).source.cast)

    def test_cast_refresh_targets_next_drawing_after_render_time(self):
        clock = motion.Motion()
        clock.sample("idle",0)
        pose = clock.sample("magic",1)
        self.assertEqual(clock.next_delay(pose,1.007),27)
        self.assertEqual(clock.next_delay(pose,1.050),5)
        self.assertEqual(clock.next_delay(pose,1.007,True),200)
        self.assertEqual(clock.next_delay(clock.sample("magic",2),2.01),motion.INTERVAL)

    def test_cast_yields_to_attention_and_reduced_motion_without_replaying(self):
        for action in ("pending","left","sleep","magic"):
            clock = motion.Motion()
            clock.sample("idle",0)
            clock.sample("magic",1)
            self.assertEqual(clock.sample("magic",1.04).cast,1)
            next_pose = clock.sample(action,1.05,reduced=action=="magic")
            self.assertEqual(next_pose.action,action)
            self.assertIsNone(next_pose.cast)
            if action == "pending":
                self.assertEqual((next_pose.notice,next_pose.source.cast),(0,1))
            else:
                self.assertIsNone(next_pose.source)
            self.assertIsNone(clock.sample("magic",1.12).cast)
        clock = motion.Motion()
        clock.sample("idle",0)
        self.assertEqual(clock.sample("magic",1,True),motion.Pose("magic"))
        self.assertIsNone(clock.sample("magic",1.05).cast)

    def test_short_jobs_unwind_only_the_displayed_part_and_resume_without_nesting(self):
        for length in (.02,.08,.32,.72):
            clock = motion.Motion(eye_seed=34)
            clock.sample("idle",0)
            origin = clock.sample("idle",11.3)
            clock.sample("magic",11.31)
            start = 11.31+length
            last = clock.sample("magic",start)
            back = clock.sample("idle",start+.003)
            self.assertEqual((back.action,back.cast),("idle",last.cast))
            halfway = clock.sample("idle",start+.003+clock.duration/2)
            self.assertLessEqual(halfway.cast,back.cast)
            resumed = clock.sample("magic",clock.previous+.001)
            self.assertEqual((resumed.cast,resumed.source),(halfway.cast,origin))
            clock.sample("idle",clock.previous+.001)
            settled = clock.sample("idle",clock.changed+clock.duration+.002)
            self.assertEqual(settled,origin)

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_cast_drawings_match_both_surfaces_and_join_the_luminous_orb(self):
        desktop,preview = sprites.Painter(),sprites.Painter(False)
        clock = motion.Motion(eye_seed=34)
        clock.sample("idle",0)
        origin = clock.sample("idle",11.3)
        frames = []
        for i in range(25):
            pose = clock.sample("magic",11.31+i/30)
            frame = preview.frame(pose)
            self.assertEqual(frame[3::4],desktop.frame(pose)[3::4])
            frames.append(frame)
        self.assertEqual(frames[0],preview.frame(origin))
        self.assertEqual(frames[-2],frames[-1])
        self.assertEqual(len(set(frames[4:23])),19)
        def area(frame,x,y,w,h):
            return b"".join(frame[(r*192+x)*4:(r*192+x+w)*4] for r in range(y,y+h))
        feet = [area(p,82,183,14,20) for p in frames]
        self.assertEqual(len(set(feet[:17])),1)
        # The two original paintings shade the shoes differently but share
        # the same support foot and ground line after the stance settles.
        self.assertEqual({sprites.bounds(foot,14) for foot in feet},{(0,0,14,18)})
        # The original seed expands, then the new star brightens gradually.
        self.assertGreater(max(area(frames[10],92,105,8,6)[2::4]),240)
        core = [max(area(f,94,112,4,4)[1::4]) for f in frames[17:24]]
        self.assertLess(core[0],160)
        self.assertGreater(core[-1],245)
        self.assertTrue(all(0 < y-x < 32 for x,y in zip(core,core[1:])))

    def test_orb_clock_skips_late_ticks_stops_and_does_not_restart_cast(self):
        m = motion.Motion()
        m.sample("idle",0)
        m.sample("magic",1)
        for i in (*range(129), 154, 50000):
            pose = m.sample("magic",1.8+i/16)
            self.assertEqual(pose.orb,i%128)
            self.assertIsNone(pose.cast)
            self.assertIsNone(pose.source)
        self.assertEqual(m.sample("magic",3200,True),motion.Pose("magic"))
        self.assertEqual(m.sample("magic",3201,True),motion.Pose("magic"))
        last = m.sample("magic",3202)
        waiting = m.sample("pending",3202.01)
        self.assertEqual((waiting.action,waiting.orb,waiting.source),("pending",0,last))
        self.assertIsNone(m.sample("pending",3203).source)

    def test_sustained_cast_keeps_two_breaths_in_step_and_blinks_independently(self):
        clock = motion.Motion(eye_seed=9)
        clock.sample("idle",0)
        clock.sample("magic",1)
        poses = [clock.sample("magic",1.8+i/32) for i in range(32*32)]
        self.assertTrue(all(p.lift == p.compression == p.lean == p.gaze == 0 for p in poses))
        self.assertEqual([p.breath for p in poses[::2]],list(range(64))*8)
        self.assertEqual([p.orb for p in poses[::2]],list(range(128))*4)
        self.assertTrue(all(p.source is None and p.cast is None for p in poses))
        self.assertEqual({p.frame for p in poses},{0,1,2})
        self.assertNotEqual([p.frame for p in poses[:256]],[p.frame for p in poses[256:512]])
        self.assertEqual(clock.sample("magic",1801.8).orb,0)
        self.assertEqual(clock.sample("magic",1802,True),motion.Pose("magic"))
        self.assertIsNone(clock.sample("pending",1802.01).breath)

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_sustained_cast_has_no_neck_gaps_or_foot_slide(self):
        desktop,preview = sprites.Painter(),sprites.Painter(False)
        base = preview.original["magic"][0]
        for i in range(128):
            pose = motion.magic_pose(.8+i/16)._replace(frame=0)
            pixels = preview.frame(pose)
            if not i:
                self.assertEqual(pixels,base)
            # Only the plume moves below the waist. Restore its exact
            # mask before checking the entire skirt and planted feet.
            resting = sprites._with_tail(bytearray(pixels),preview.tails[0])
            self.assertEqual(resting[140*192*4:],base[140*192*4:])
            self.assertEqual(pixels[3::4],desktop.frame(pose)[3::4])
            # The back locks must cover the neck as the skull rises.
            for y in range(79,140):
                start = (192*y+57)*4
                self.assertGreater(min(pixels[start+3:start+77*4:4]),240,(i,y))
            for lid in (1,2):
                blink = preview.frame(pose._replace(frame=lid))
                self.assertNotEqual(pixels,blink)
                self.assertEqual(pixels[3::4],blink[3::4])
                self.assertEqual(pixels[:68*192*4],blink[:68*192*4])
                self.assertEqual(pixels[92*192*4:],blink[92*192*4:])

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_cast_flow_preserves_face_rose_light_palms_and_shoes(self):
        p = sprites.Painter(False)
        for i in range(128):
            pose = motion.magic_pose(.8+i/16)._replace(frame=i%3)
            base = p._magic(pose,flow=False)
            pixels = p.frame(pose)
            self.assertEqual(pixels == base,i==0)
            restored = bytearray(sprites._with_tail(bytearray(pixels),p.tails[0]))
            for x,y,w,h in [(80,0,37,24),(37,58,20,36),(140,70,17,24),
                            (17,94,39,46),(136,94,39,46)]:
                for row in range(y,y+h):
                    start = (192*row+x)*4
                    restored[start:start+w*4] = base[start:start+w*4]
            self.assertTrue(restored==base,i)
        m = motion.Motion()
        m.sample("idle",0)
        m.sample("magic",1)
        raised = m.sample("magic",3.6)
        self.assertNotEqual(p.frame(raised),p._magic(raised,flow=False))
        self.assertEqual(p.frame(m.sample("magic",3.61,True)),p.original["magic"][0])
        # Share the question clock but retain a live orb only from casting.
        last = m.sample("magic",3.7)
        waiting = m.sample("pending",3.72)
        self.assertEqual((waiting.notice,waiting.source),(0,last))
        fresh = motion.Motion()
        fresh.sample("pending",0)
        held = m.sample("pending",4.52)
        self.assertEqual(held.held_orb,(last.orb+12)%motion.ORB_FRAMES)
        self.assertEqual(held._replace(held_orb=None),fresh.sample("pending",.8))

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_cast_secondary_motion_is_staggered_and_loops_without_a_snap(self):
        p = sprites.Painter()
        def bounds(frame,x,y,w,h):
            patch = b''.join(frame[(row*192+x)*4:(row*192+x+w)*4] for row in range(y,y+h))
            return sprites.bounds(patch,w)
        spans, crests, points = [], [], []
        for i,tail in enumerate(p.magic_tails):
            pixels = p.frame(motion.magic_pose(.8+i/16))
            spans.append(bounds(pixels,17,107,158,32)[2])
            crests.append(bounds(pixels,80,0,37,20)[1])
            points.append(bounds(pixels,160,140,30,60)[1])
            rows = [tail[y*78*4+3:(y+1)*78*4:4] for y in range(60)]
            self.assertLess(max(row[-1] for row in rows),8)
            self.assertLess(max(rows[-1]),8)
            self.assertTrue(any((b'\0'+bytes(v>=128 for v in row[48:])).count(b'\0\1')>=2
                                for row in rows[15:31]),i)
        self.assertGreater(max(spans[:64]),max(spans[64:]))
        self.assertGreaterEqual(max(spans[64:])-spans[0],5)
        self.assertGreaterEqual(max(crests)-min(crests),3)
        self.assertGreaterEqual(max(points)-min(points),5)
        self.assertGreater(points.index(min(points)),spans.index(max(spans)))
        for track,limit in ((spans,2),(crests,1),(points,1)):
            self.assertLessEqual(max(abs(v-track[i-1]) for i,v in enumerate(track)),limit)

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_palms_follow_the_star_and_share_the_load(self):
        p = sprites.Painter(False)
        def height(pixels,x,y,w,h,weight):
            rows = []
            for r in range(y,y+h):
                j = (192*r+x)*4
                rows.append(sum(weight(*pixels[k:k+4]) for k in range(j,j+4*w,4)))
            return y+sum(i*v for i,v in enumerate(rows))/sum(rows)

        def sample(i):
            frame = p.frame(motion.magic_pose(.8+i/16))
            core = height(frame,91,107,10,12,lambda b,g,r,a:max(0,g-224))
            # Track the white fabric between the rim and the cuffs. A red
            # excess here now measures reflected light instead of the palms.
            palms = [height(frame,x,110,5,17,lambda b,g,r,a:int(g>200)) for x in (75,112)]
            return core,*palms

        rest = sample(0)
        first, second = sample(30),sample(94)
        for raised in (first,second):
            for a,b in zip(rest,raised):
                self.assertGreater(a-b,1.4)
        self.assertGreater(first[1]-first[2],second[1]-second[2])
        for i in range(128):
            core,left,right = sample(i)
            for palm in (left,right):
                self.assertTrue(4.5 < palm-core < 9.5,(i,core,palm))
        self.assertEqual(sample(128),rest)

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_orb_is_local_and_follows_the_body_on_both_surfaces(self):
        desktop,preview = sprites.Painter(), sprites.Painter(False)
        self.assertEqual(len(set(preview.orbs)),128)
        base = preview.original["magic"][0]
        for i in range(0,128,7):
            pose = motion.Pose("magic",orb=i)
            f = preview.frame(pose)
            self.assertEqual(f[3::4],desktop.frame(pose)[3::4])
            self.assertEqual(f[3::4],base[3::4])
            self.assertEqual(preview.frame(pose._replace(lift=3))[:-3*192*4],f[3*192*4:])
            out = bytearray(f)
            sprites._stamp(out,preview.orbs[0],64,76,64)
            self.assertEqual(out,base)

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_orb_loop_has_visible_reflections_and_no_seam(self):
        patches = sprites.Painter(False).orbs
        delta = [sum(abs(a-b) for a,b in zip(old,new))
                 for old,new in zip(patches[-1:]+patches[:-1],patches)]
        self.assertLess(delta[0],1.5*max(delta[1:]))
        # The star's white center stays bright. Its points wax and wane.
        for x,y in ((96,111),(83,83),(109,81),(96,95),(78,124),(75,126)):
            green = [tile[4*((y-76)*64+x-64)+1] for tile in patches]
            self.assertGreater(max(green)-min(green),5,(x,y))

    def test_tail_has_its_own_cycle_and_yields_to_other_actions(self):
        m = motion.Motion(eye_seed=34)
        poses = [m.sample("idle", ms/1000) for ms in range(0, 13000, motion.INTERVAL)]
        self.assertEqual([k for k,_ in groupby(p.tail for p in poses)], list(range(156)))
        self.assertEqual(m.sample("idle", 13).tail, 0)
        self.assertNotEqual(m.last_pose.breath, 0)
        self.assertEqual(m.sample("idle", 264.5).tail, 54)
        self.assertIsNone(m.sample("idle", 265, reduced=True).tail)
        for i, action in enumerate(("pending", "magic", "sleep", "left", "right")):
            t = 270 + i*5
            self.assertEqual(m.sample(action, t).tail,0 if action=="sleep" else None)
            # The sleeping plume starts with a smaller, delayed sweep.
            self.assertEqual(m.sample(action, t+1).tail,1 if action=="sleep" else None)
            start = m.sample("idle", t+2)
            if action in motion.FLIGHT:
                self.assertIsNone(start.tail)
            extra = .8 if action=="pending" else 0
            if action in motion.FLIGHT:
                self.assertEqual(m.sample("idle",t+2.5).tail,144)
                self.assertEqual(m.sample("idle",t+2.8).tail,9)
            elif action=="sleep":
                self.assertEqual(m.sample("idle",t+4).tail,6)
            else:
                self.assertEqual(m.sample("idle", t+2.5+extra).tail, 6)

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_tail_preserves_breath_eyes_feet_and_loops_smoothly(self):
        desktop, preview = sprites.Painter(), sprites.Painter(False)
        self.assertEqual(len(set(preview.tails)), 155)  # both sweeps share the rest pose
        self.assertEqual(preview.tails[0], preview.tails[78])
        tips = []
        for i, patch in enumerate(preview.tails):
            pose = motion.Pose("idle", frame=(i//2)%3, breath=i%48, tail=i,
                               gaze=0 if (i//2)%3 else motion.GAZE_STEPS[i%4])
            base = preview.frame(pose._replace(tail=None))
            frame = preview.frame(pose)
            self.assertEqual(desktop.frame(pose)[3::4], frame[3::4])
            self.assertEqual(frame == base, i in (0, 78))
            restored = bytearray(frame)
            for y in range(140,200):
                x = 128 if y < 149 else 112
                area = slice(4*(y*sprites.W+x), 4*(y*sprites.W+190))
                restored[area] = base[area]
            self.assertEqual(restored, base, i)
            rows = [patch[y*78*4+3:(y+1)*78*4:4] for y in range(60)]
            self.assertLess(max(row[-1] for row in rows), 8)
            self.assertLess(max(rows[-1]), 8)
            # Above the crook, two locks must still be separated at native size.
            locks = [bytes(v >= 128 for v in row[48:]) for row in rows[18:30]]
            self.assertTrue(any((b'\0'+row).count(b'\0\1') >= 2 for row in locks), i)
            tips.append((max(x for row in rows for x,v in enumerate(row) if v >= 128),
                         next(y for y,row in enumerate(rows) if max(row[48:]) >= 128)))
        # Track the actual point and crest across the seam as well as both sweeps.
        for axis in zip(*tips):
            self.assertGreaterEqual(max(axis)-min(axis), 6)
            self.assertLessEqual(max(abs(value-axis[i-1]) for i,value in enumerate(axis)), 1)

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_plume_survives_landing_and_static_front_poses(self):
        p = sprites.Painter(False)
        def plume(pose):
            frame = p.frame(pose)
            return b''.join(frame[4*(192*y+160):4*(192*y+190)] for y in range(155,184))
        resting = plume(motion.Pose("idle", breath=0, tail=0))
        self.assertGreater(max(resting[3::4]), 240)
        for action in ("idle", "magic", "pending"):
            self.assertEqual(plume(motion.Motion().sample(action, 0, reduced=True)), resting)
        for side in motion.FLIGHT:
            m = motion.Motion()
            m.sample(side, 0)
            m.sample("idle", 1)
            for ms in range(0, m.config.landing_ms+100, motion.INTERVAL):
                pose = m.sample("idle", 1+ms/1000)
                if pose.action == "idle":
                    self.assertGreater(max(plume(pose)[3::4]), 240)

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_all_gazes_stay_inside_both_eyes_at_every_breath(self):
        desktop, preview = sprites.Painter(), sprites.Painter(False)
        for i in range(motion.BREATH_FRAMES):
            pose = motion.Pose("idle", breath=i)
            base = preview.frame(pose)
            variants = {base}
            for gaze in motion.GAZE_STEPS:
                look = pose._replace(gaze=gaze)
                frame = preview.frame(look)
                variants.add(frame)
                self.assertEqual(frame[3::4], base[3::4])
                self.assertEqual(desktop.frame(look)[3::4], base[3::4])
                # Restore only the eye rectangles. Everything else must match.
                restored = bytearray(frame)
                for x in (69,98):
                    for y in range(71,92):
                        start = 4*(y*sprites.W+x)
                        restored[start:start+4*23] = base[start:start+4*23]
                self.assertEqual(restored, base, (i,gaze))
            self.assertEqual(len(variants),5)

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_idle_blink_changes_only_the_eyes(self):
        frames = sprites.frames("idle", False)
        self.assertEqual(len(set(frames)), 3)
        for frame in frames[1:]:
            self.assertEqual(frame[3::4], frames[0][3::4])
            changed = set()
            for i in range(0, len(frame), 4):
                if frame[i:i+4] == frames[0][i:i+4]:
                    continue
                y, x = divmod(i//4, sprites.W)
                self.assertTrue(71 <= y < 90 and (65 <= x < 91 or 99 <= x < 124), (x, y))
                changed.add(x < 96)
            self.assertEqual(changed, {True, False})

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_local_sleep_grade_preserves_coverage_and_luminance(self):
        from type_b import art
        cfg = art.read()
        current = sprites.legacy_frames("sleep", False, config=cfg)
        cfg.sleep_purple_trim = 0
        for old,new in zip(sprites.legacy_frames("sleep",False,config=cfg),current):
            self.assertEqual(old[3::4],new[3::4])
            self.assertNotEqual(old,new)
            for i in range(0,len(old),4):
                db,dg,dr = (new[i+j]-old[i+j] for j in range(3))
                self.assertLessEqual(abs(.0722*db+.7152*dg+.2126*dr),1)

    def test_transition_endpoints_and_attention_preemption(self):
        for before,after in (("idle","magic"),("magic","idle")):
            m = motion.Motion()
            old = m.sample(before,0)
            start = m.sample(after,1)
            self.assertEqual(start.source,old)
            mid = m.sample(after,1+m.duration/2)
            if after == "magic":
                self.assertEqual((start.cast,mid.cast),(0,12))
            else:
                self.assertEqual((start.release,mid.release),(0,15))
            self.assertIsNone(m.sample(after,2).source)
            pending = m.sample("pending",2.01)
            self.assertEqual(pending.action, "pending")
            self.assertEqual((pending.notice,pending.source.action),(0,after))
            self.assertEqual(m.sample("magic",2.02).source,pending)

    def test_wake_shows_only_one_pose_throughout(self):
        m = motion.Motion()
        m.sample("sleep",0)
        old = m.sample("sleep",2)
        poses = [m.sample("idle",3+i/60) for i in range(121)]
        self.assertEqual(poses[0].drowsy.wake_edge,motion.WakeEdge(old.hair,old.sleep_mark,8))
        self.assertEqual(poses[0].drowsy.hands,old.drowsy.hands)
        self.assertTrue(all(p.source is None for p in poses))
        self.assertTrue(any(p.wings is not None for p in poses))
        lids = [p.drowsy.lid if p.drowsy else 0 for p in poses]
        self.assertEqual([k for k,_ in groupby(lids)],list(range(7,-1,-1)))
        self.assertIsNone(poses[-1].drowsy)
        self.assertGreaterEqual(lids.count(4),12)
        self.assertEqual(poses[-1],motion.Pose("idle",breath=6,hair=6,tail=6))

    def test_wake_lifts_the_head_steadily_and_yields_at_any_stage(self):
        for phase in range(96):
            clock = motion.Motion()
            clock.sample("sleep",0)
            old = clock.sample("sleep",phase/8)
            steps = [clock.sample("idle",12+i/30) for i in range(61)]
            self.assertTrue(all(q.breath==q.hair%48 and not q.gaze and not q.frame for q in steps))
            self.assertEqual(steps[0].breath,old.breath)
            for field in ("dip","tilt","hands","lid"):
                values = [getattr(q.drowsy,field) if q.drowsy else 0 for q in steps]
                self.assertEqual(values[0],getattr(old.drowsy,field))
                self.assertTrue(all(a>=b for a,b in zip(values,values[1:])))
                self.assertEqual(values[-1],0)
            self.assertTrue(steps[13].drowsy.dip<old.drowsy.dip and steps[13].drowsy.hands==40)
            self.assertEqual(steps[36].drowsy.lid,0)
            self.assertTrue(all(q.wings is None for q in steps[57:]))
        for dt in (.13,.64,1.1,1.79):
            for action in ("pending","left","right","magic","idle"):
                clock = motion.Motion()
                clock.sample("sleep",0)
                clock.sample("sleep",9)
                clock.sample("idle",10)
                last = clock.sample("idle",10+dt)
                q = clock.sample(action,10+dt+.01,reduced=action=="idle")
                if action=="idle":
                    self.assertEqual(q,motion.Pose("idle"))
                elif action in ("pending","magic"):
                    self.assertEqual(q.action, "idle")
                    self.assertEqual(clock.sample(action,12).action, action)
                else:
                    self.assertEqual((q.action,q.source),(action,last))

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_wake_preserves_first_frame_and_feet_and_fades_the_last_letters(self):
        desktop,preview = sprites.Painter(),sprites.Painter(False)
        for phase in (0,19,47,48,72,95):
            m = motion.Motion()
            m.sample("sleep",0)
            old = m.sample("sleep",phase/8)
            steps = [m.sample("idle",12+i/30) for i in range(61)]
            for p in (desktop,preview):
                self.assertTrue(p.frame(old)==p.frame(steps[0]),phase)
            frames = [preview.frame(q) for q in steps]
            for row in range(179,202):
                shoes = slice(row*768+70*4,row*768+112*4)
                self.assertTrue(all(f[shoes]==frames[0][shoes] for f in frames))
            self.assertTrue(all(f[200*768:]==frames[0][200*768:] for f in frames))
            marks = [sum(sum(f[(y*192+150)*4+3:(y*192+190)*4:4]) for y in range(4,56))
                     for f in frames[:13]]
            self.assertEqual(marks[-1],0)
            self.assertTrue(all(a>=b for a,b in zip(marks,marks[1:])))
            if phase:
                self.assertGreaterEqual(len(set(marks)),7)
            if phase==72:
                edge = [next(x for x in range(16,55) if any(f[4*(y*192+x)+3]>100 for y in range(105,140)))
                        for f in frames]
                self.assertGreaterEqual(edge[0]-min(edge),6)
                # Sleeping wings are slightly open. Compare the closed
                # silhouette just before stretching with the return to idle.
                self.assertEqual(edge[12],edge[-1])
                self.assertTrue(all(abs(a-b)<=1 for a,b in zip(edge,edge[1:])))

    def test_fallback_events_priorities_and_expiry(self):
        self.assertEqual(motion.requested_state("sleep","right","magic","pending"),"pending")
        self.assertEqual(motion.requested_state("sleep","right","magic"),"magic")
        m = motion.Motion()
        m.trigger("celebrate")
        m.trigger("recharge")
        m.trigger("warn")
        self.assertEqual([m.sample("idle",t).event for t in (0,.61,1.22,1.83)],
                         ["warn","recharge","celebrate",""])
        m.trigger("warn")
        self.assertEqual(m.sample("pending",2).event,"")
        self.assertEqual(m.sample("idle",3).event,"")

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_legacy_reference_art_is_unchanged(self):
        for name,digest in (("idle","fac58513e0f3195196ba30dbd55d87e022efaa7c304fbd8e068769c24feecdd1"),
                            ("magic","88a71cb11269878effd9c8a82cc2a049561553d27c474b83fc09d189ec46f344")):
            self.assertEqual(sha256(sprites.legacy_frames(name)[0]).hexdigest(),digest)
        for action in ("left","right"):
            for frame in sprites.legacy_frames(action):
                x,y,w,h = sprites.bounds(frame)
                self.assertEqual(y+h,197)
                self.assertLessEqual(abs(x+w/2-96),.5)
    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_pearl_reference_and_asymmetric_horn_art(self):
        # Pin the reviewed drawings. Only the right-facing profile hides the hair rose.
        painter = sprites.Painter()
        locked = {
            "idle": "f1af1d59b0bf7d2a6ecd524e6d8e96f8c02d33e98f7ddcc55a08b32eb0d38f73",
            "magic": "e84f2937edabca1cb27e6c196707294b3066ad790d361502f8eb01a18e5f7540",
            "left": "4f6b86e1bc8d350af8bb0f95bce795baee88ea3453d6b13928e965d992851f69",
            "turn": "4fd12c5638bfbaae19bc51cebeb36a85e4016cc289f7a27575cc7ad5c4db22fb",
            "right": "e99b2cf2b3d05230e673bd1f24d3238e05c2202c78bda81cf1ea50c3673d0b3a",
            "pending": "edd47a0388e12facebc573998062e868593618bc807e66a48ee8de62fa493047",
        }
        gloves = {
            "magic": ("9efbcb09ce8bc07dcc529f2cc0bcfbce4e255d1b3a71cef6c97d461ce6b7812b",
                      [(72,111,85,128),(106,111,120,128)]),
            "left": ("05c57abd147b51a93006698bfc4df36cde2d0647ebf135b91a29fc909bffb858",
                     [(44,126,64,140)]),
            "turn": ("1ed8fecc6d8c54d5995c57a1502ad7f28bf8d765f5cd9c9ff4642ef56ab64563",
                     [(65,109,75,121),(114,131,131,145)]),
            "right": ("08c1744dc67343296479fb040a7f21c10f2e6904546b43afdbc5631f53f637e8",
                      [(159,124,172,138)]),
        }
        for action, digest in locked.items():
            frame = sprites.frames(action)[0]
            original = bytearray(frame)
            if action in gloves:
                # Keep the old drawing pinned outside the gloves, including
                # every alpha value. Pin the finished white gloves as well.
                finished, boxes = gloves[action]
                self.assertEqual(sha256(frame).hexdigest(),finished,action)
                name = "turn.png" if action == "turn" else f"{action}-01.png"
                path = sprites.MOTION.parent / "design" / "pearl-dragon" / "poses" / name
                # Private reference drawings are absent from the source
                # distribution. The complete shipped frame is pinned above.
                if path.parent.is_dir():
                    source = sprites._read_pngs([path],208,True)[0]
                    self.assertEqual(source[3::4],frame[3::4],action)
                    for x0,y0,x1,y1 in boxes:
                        for y in range(y0,y1):
                            region = slice(4*(192*y+x0),4*(192*y+x1))
                            original[region] = source[region]
                    self.assertEqual(sha256(original).hexdigest(),digest,action)
            else:
                self.assertEqual(sha256(original).hexdigest(),digest,action)
            # The longer tuft extends rightward. Check the original anchor and
            # ensure no other part of the approved drawings moves with it.
            rendered = bytearray(painter.frame(motion.Pose(action)))
            if action == "magic":
                for y in range(76,140):
                    region = slice(4*(192*y+64),4*(192*y+128))
                    rendered[region] = frame[region]
            if action == "pending":
                for y in range(4,60):
                    region = slice(4*(192*y+140),4*(192*y+188))
                    rendered[region] = frame[region]
            if action in ("idle", "magic", "pending"):
                for y in range(140,200):
                    x = 128 if y < 149 else 112
                    region = slice(4*(192*y+x), 4*(192*y+190))
                    rendered[region] = frame[region]
            self.assertEqual(rendered,frame,action)
            x,y,w,h = sprites.bounds(frame)
            self.assertEqual(y+h,201)
            if action != "pending":
                self.assertLessEqual(abs(x+w/2-96),.5)

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_preview_and_desktop_share_every_cel(self):
        desktop, preview = sprites.Painter(), sprites.Painter(False)
        for action, count in sprites.COUNTS.items():
            for index in range(count):
                pose = motion.Pose(action, index)
                native, straight = desktop.frame(pose), preview.frame(pose)
                self.assertEqual(straight[3::4],native[3::4])
                for ch in range(3):
                    self.assertLessEqual(max(abs(v-round(s*a/255)) for v,s,a in
                        zip(native[ch::4],straight[ch::4],straight[3::4])),1)

    def test_takeoff_clock_hands_off_to_the_first_downstroke(self):
        for side in motion.FLIGHT:
            m = motion.Motion()
            m.sample("idle",0)
            old = m.sample("idle",8)
            poses = [m.sample(side,8.1+i/30) for i in range(18)]
            self.assertEqual([p.takeoff for p in poses],list(range(18)))
            self.assertEqual(m.next_delay(poses[0],8.106),28)
            self.assertTrue(all(p.source==old for p in poses[:6]))
            self.assertTrue(all(p.source is None for p in poses[6:]))
            cruising = [m.sample(side,8.7+i/30) for i in range(43)]
            self.assertEqual([p.cruise for p in cruising],list(range(42))+[0])
            self.assertEqual([i for i,_ in groupby(p.frame for p in cruising)],
                             [3,4,5,6,7,0,1,2]*2+[3])
            self.assertLessEqual(abs(poses[-1].lift-cruising[0].lift),2)
            late = motion.Motion()
            late.sample("idle",0)
            late.sample(side,8.1)
            self.assertEqual(late.sample(side,8.7+35/30),cruising[35])
            self.assertIsNone(late.source)

    def test_takeoff_release_reversal_and_preemption(self):
        for i in range(18):
            for action in ("idle","pending","magic","right","sleep","left"):
                m = motion.Motion()
                m.sample("idle",0)
                m.sample("left",1)
                t = 1+i/30
                m.sample("left",t)
                p = m.sample(action,t+.001,reduced=action=="left")
                if action == "idle":
                    if i < 6:
                        self.assertIsNotNone(p.breath)
                        self.assertIsNone(m.landing)
                    else:
                        self.assertEqual(p.action,"turn")
                elif action == "right":
                    if i < 11:
                        self.assertEqual((p.action,p.takeoff),("right",i))
                    else:
                        self.assertEqual(p.action,"turn")
                        self.assertIsNone(p.source)
                    self.assertEqual(m.sample("right",2).action,"right")
                else:
                    self.assertEqual(p.action,action)
                    self.assertIsNone(p.takeoff)
                    self.assertIsNone(p.source)
                    if action == "left":
                        self.assertEqual(p,motion.Pose("left"))
            self.assertIsNone(m.sample("left",t+.04).takeoff)

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_takeoff_inherits_both_stances_and_keeps_the_foot_planted(self):
        for painter in (sprites.Painter(),sprites.Painter(False)):
            for side in motion.FLIGHT:
                for t in (.5,2.75,3.78,8.4,11.35):
                    m = motion.Motion(eye_seed=34)
                    m.sample("idle",0)
                    old = painter.frame(m.sample("idle",t))
                    frames = [painter.frame(m.sample(side,t+.01+i/30,
                              velocity=550 if side=="right" else -550)) for i in range(18)]
                    self.assertEqual(frames[0],old)
                    self.assertEqual(len(set(frames)),18)
                    def sole(b):
                        return b"".join(b[4*(y*192+82):4*(y*192+96)] for y in range(183,203))
                    for frame in frames[:6]:
                        self.assertEqual(sole(frame),sole(old))
                    boxes = [sprites.bounds(b,threshold=8) for b in frames]
                    self.assertTrue(all(x>0 and y>0 and x+w<192 and y+h<208 for x,y,w,h in boxes))
                    self.assertEqual(boxes[4][1]-boxes[0][1],6)
                    self.assertLess(sum(boxes[11][1::2]),sum(boxes[0][1::2])-8)
                    self.assertGreater(boxes[9][2],boxes[5][2])

    def test_flight_airflow_staggers_acceleration_and_release(self):
        for direction,side in enumerate(motion.FLIGHT):
            m = motion.Motion()
            speed = 480 if direction else -480
            poses = [m.sample(side,i/30,velocity=speed if i<12 else 0) for i in range(43)]
            self.assertEqual([p.cruise for p in poses],list(range(42))+[0])
            hair,hem,tip = poses[3].airflow
            self.assertGreater(hair,hem)
            self.assertGreater(hem,tip)
            self.assertTrue(min(poses[11].airflow)>=18)
            hair,hem,tip = poses[14].airflow
            self.assertLess(hair,hem)
            self.assertLess(hem,tip)
            self.assertLess(min(p.airflow[2] for p in poses[19:]),0)
            self.assertEqual(poses[-1].airflow,poses[0].airflow)
            late = motion.Motion()
            late.sample(side,0)
            self.assertEqual(late.sample(side,11/30,velocity=speed).airflow,poses[11].airflow)
            self.assertEqual(late.sample(side,4200).airflow,poses[0].airflow)

    def test_vertical_airflow_preserves_heading_and_posture(self):
        for side in motion.FLIGHT:
            poses = []
            for vertical in (-550,0,550):
                m = motion.Motion()
                m.sample(side,0)
                poses.append(m.sample(side,.5,vertical=vertical))
            self.assertEqual(len(set(p._replace(airflow=None) for p in poses)),1)
            for up,still,down in zip(*(p.airflow for p in poses)):
                self.assertLess(up,still)
                self.assertGreater(down,still)

    def test_flight_airflow_resets_on_landing_preemption_and_reduce_motion(self):
        for action in ("pending","magic","idle","sleep","right","left"):
            m = motion.Motion()
            m.sample("idle",0)
            m.sample("left",1,velocity=-650)
            self.assertIsNone(m.sample("left",1.55,velocity=-650).airflow)
            self.assertEqual(m.sample("left",1.6,velocity=-650).airflow,(0,0,0))
            self.assertGreater(min(m.sample("left",1.94,velocity=-650).airflow),16)
            p = m.sample(action,2,reduced=action=="left",velocity=650)
            self.assertIsNone(p.airflow)
            if action=="right":
                self.assertEqual(p.action,"turn")
                self.assertIsNone(p.source)
                self.assertEqual(m.sample(action,2.2,velocity=650).bank.flight.cruise,18)
                self.assertEqual(m.sample(action,2.4,velocity=650).cruise,24)
            else:
                self.assertEqual(m.air,[(0.,0.)]*3)

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_flight_layers_move_independently_and_keep_face_and_boots(self):
        p = sprites.Painter()
        for direction,side in enumerate(motion.FLIGHT):
            for tick in (0,13):
                pose = motion.Pose(side,cruise=tick,airflow=(0,0,0))
                rest = p.frame(pose)
                layers = [p.frame(pose._replace(airflow=steps)) for steps in
                          ((20,0,0),(0,20,0),(0,0,20),(26,26,26),(-6,-6,-6))]
                self.assertEqual(len(set(layers+[rest])),6)
                for b in layers:
                    self.assertEqual(b[:60*192*4],rest[:60*192*4])
                    self.assertEqual(b[183*192*4:],rest[183*192*4:])
                    for y in range(65,123):
                        a,z = (118,170) if direction else (35,98)
                        row = slice((y*192+a)*4,(y*192+z)*4)
                        self.assertEqual(b[row],rest[row])
            start = direction*sprites.AIR_COUNT
            for tuft in p.flight_layers[2][start:start+sprites.AIR_COUNT]:
                x,y,w,h = sprites.bounds(tuft,sprites.AIR_W,threshold=2)
                self.assertTrue(x>0 and y>0 and x+w<sprites.AIR_W and y+h<sprites.AIR_H)

    def test_cruise_pairs_two_beats_with_a_delayed_rise(self):
        for side in motion.FLIGHT:
            m = motion.Motion()
            poses = [m.sample(side,10+i/30) for i in range(84)]
            self.assertEqual(poses[:42],poses[42:])
            for beat,peak in ((poses[:20],4),(poses[20:42],5)):
                self.assertEqual(beat[0].frame,3)
                self.assertEqual(beat[-1].frame,2)
                heights = [p.lift for p in beat]
                self.assertEqual(heights.index(max(heights)),peak)
                self.assertEqual(beat[heights.index(min(heights))].frame,7)
            self.assertGreater(poses[4].lift,poses[24].lift)
            self.assertLess(max(abs(p.lift-q.lift) for p,q in zip(poses,poses[1:])),1.1)
            self.assertEqual(m.next_delay(poses[-1],10+83/30+.006),28)
            self.assertEqual(m.sample(side,12.8,True,velocity=320), motion.Pose(side))
            self.assertEqual(m.sample(side,13.5).cruise,21)

    def test_cruise_reacts_to_speed_without_restarting_the_beat(self):
        for side,sign in (("left",-1),("right",1)):
            m = motion.Motion()
            moving = [m.sample(side,i/30,velocity=sign*700) for i in range(21)]
            self.assertTrue(11<sign*moving[-1].lean<=12)
            self.assertLess(abs(m.sample(side,1).lean),4)
            self.assertEqual(m.sample(side,3600*7+1.4).cruise,0)
            for action in ("pending","magic","idle"):
                m = motion.Motion()
                m.sample(side,0)
                m.sample(side,1,velocity=sign*240)
                pose = m.sample(action,1.01)
                self.assertIsNone(pose.cruise)
                self.assertEqual(pose.action,"turn" if action=="idle" else action)

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_cruise_outlines_match_and_keep_clear_of_the_window(self):
        native,preview = sprites.Painter(),sprites.Painter(False)
        for side,sign in (("left",-1),("right",1)):
            m = motion.Motion()
            m.sample(side,0)
            for i in range(42):
                pose = m.sample(side,1.4+i/30,velocity=sign*650)
                a,b = native.frame(pose),preview.frame(pose)
                self.assertEqual(a[3::4],b[3::4])
                x,y,w,h = sprites.bounds(a,threshold=5)
                self.assertTrue(x>0 and y>0 and x+w<192 and y+h<208)
            start = motion.FLIGHT.index(side)*42
            patches = native.flight_wings[start:start+42]
            self.assertGreaterEqual(len(set(patches)),38)
            changes = [sum(abs(x-y) for x,y in zip(a[::4],b[::4]))
                       for a,b in zip(patches,patches[1:]+patches[:1])]
            self.assertGreater(sum(changes[14:19])/5,1.5*sum(changes[:13])/13)
            self.assertLess(changes[-1],max(changes[14:19]))

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_wing_cels_keep_the_reviewed_profiles_and_horns(self):
        for side in motion.FLIGHT:
            frames = sprites.frames(side)
            self.assertEqual(len(set(frames)), 8)
            # The wing may cover loose hairs but must never redraw the face or hairpin.
            for frame in frames[1:]:
                for y in range(sprites.H):
                    row = y*sprites.W*4
                    if side == "left":
                        x = 105 if y < 90 else 82
                        fixed = slice(row, row+x*4)
                    else:
                        x = 100 if y < 88 else 122
                        fixed = slice(row+x*4, row+sprites.W*4)
                    self.assertEqual(frame[fixed], frames[0][fixed], (side, y))
                self.assertEqual(frame[161*sprites.W*4:], frames[0][161*sprites.W*4:])

    def test_drag_trails_the_pointer_and_rebounds_once_at_a_hard_stop(self):
        for side,sign in (("left",-1),("right",1)):
            m,free = motion.Motion(),motion.Motion()
            samples = []
            for i in range(36):
                x = -1920+sign*min(i,12)*17
                speed = sign*510 if i<=12 else 0
                pose = m.sample(side,i/30,velocity=speed,pointer=(x,80))
                self.assertEqual(pose._replace(drag=None),free.sample(side,i/30,velocity=speed))
                samples.append(pose.drag)
            self.assertLess(samples[2].dx*sign,-3)
            self.assertLess(abs(samples[11].dx),.1)
            self.assertGreater(samples[14].dx*sign,3)
            self.assertGreater(samples[14].pitch*sign,.02)
            self.assertGreater(samples[14].legs,samples[14].arms)
            self.assertLess(samples[17].arms,0)
            self.assertGreater(samples[17].legs,0)
            self.assertLess(samples[19].dx*sign,0)
            self.assertTrue(all(d.dx==0 and d.dy==0 for d in samples[30:]))
            self.assertTrue(all(abs(d.dx)<=4.2 and abs(d.dy)<=2.6 for d in samples))

    def test_drag_sampling_is_time_based_and_interruptible(self):
        for fps in (15,30,60):
            m = motion.Motion()
            for i in range(fps+1):
                t = i/fps
                m.sample("right",t,pointer=(0,-500*t))
            stop = m.sample("right",1+1/15,pointer=(0,-500)).drag
            self.assertLess(stop.dy,-2)
            if fps==15:
                reference = stop
            self.assertEqual(stop,reference)
            self.assertEqual(m.sample("right",60,pointer=(0,-500)).drag.dy,0)
        for action in ("idle","left","pending","magic","sleep","right"):
            m = motion.Motion()
            m.sample("right",0,pointer=(0,0))
            m.sample("right",.3,pointer=(140,0))
            p = m.sample(action,.33,pointer=(155,0),reduced=action=="right")
            self.assertIsNone(p.drag)
            self.assertIsNone(m.drag_motion)
        m = motion.Motion()
        m.sample("right",0,pointer=(0,0))
        self.assertIsNone(m.sample("right",.3,velocity=65).drag)
        self.assertIsNone(m.drag_motion)

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_drag_joints_are_local_and_do_not_clip_during_vertical_stops(self):
        native,preview = sprites.Painter(),sprites.Painter(False)
        for side in motion.FLIGHT:
            q = motion.Pose(side,cruise=13,airflow=(26,26,26))
            rest = native.frame(q)
            self.assertEqual(native.frame(q._replace(drag=motion.DragPose(0,0,0,0,0))),rest)
            for arms,legs in ((12,0),(0,12),(-12,0),(0,-12)):
                b = native.frame(q._replace(drag=motion.DragPose(0,0,0,arms,legs)))
                self.assertNotEqual(b,rest)
                self.assertEqual(b[:110*192*4],rest[:110*192*4])
                self.assertEqual(b[164*192*4:] if arms else b[:164*192*4],
                                 rest[164*192*4:] if arms else rest[:164*192*4])
            for dy in (-35,35):
                m = motion.Motion()
                for i in range(42):
                    pose = m.sample(side,i/30,vertical=dy*30 if i<=12 else 0,
                                    pointer=(100,dy*min(i,12)))
                    frame = native.frame(pose)
                    self.assertEqual(frame[3::4],preview.frame(pose)[3::4])
                    x,y,w,h = sprites.bounds(frame,threshold=6)
                    self.assertTrue(x>0 and y>0 and x+w<192 and y+h<208)

    def test_turn_in_both_directions_never_overlays_profiles(self):
        for before, after in (("left", "right"), ("right", "left")):
            m = motion.Motion()
            self.assertEqual(m.sample(before, 0).action, before)
            for ms in range(m.config.turn_ms + 35):
                pose = m.sample(after, 1 + ms/1000, velocity=320 if after == "right" else -320)
                self.assertIsNone(pose.source)
                if pose.bank:
                    self.assertEqual(pose.bank.flight.cruise,(30+ms*30//1000)%42)
                    self.assertIsNone(pose.bank.flight.source)
                tick = None if pose.action=="turn" else (30+ms*30//1000)%42
                self.assertEqual(pose.cruise,tick)
                self.assertEqual(pose.frame,0 if tick is None else motion.CRUISE_KEYS[tick])
                if ms != m.config.turn_ms:
                    self.assertEqual(pose.action, "turn" if ms < m.config.turn_ms else after)
            self.assertEqual(m.sample(before, 2, reduced=True), motion.Pose(before))

    def test_fast_reversal_and_interruption_do_not_restore_the_wrong_side(self):
        m = motion.Motion()
        m.sample("right", 0)
        self.assertEqual(m.sample("left",1).bank.step,6)
        self.assertEqual(m.sample("right",1.03).bank.step,5)
        self.assertEqual(m.sample("right",1.07).action,"right")
        m.sample("left",1.16)
        self.assertEqual(m.sample("left",1.36).bank.step,0)
        self.assertEqual(m.sample("right",1.36).bank.step,0)
        self.assertEqual(m.sample("right",1.46).bank.step,3)
        self.assertEqual(m.sample("right",1.56).action,"right")
        self.assertEqual(m.sample("idle",1.6).action,"turn")
        self.assertIsNone(m.sample("magic",1.62).source)
        self.assertEqual(m.sample("pending",1.63).action,"pending")
        self.assertEqual(m.sample("right",1.64).action,"right")

    def test_turn_brakes_banks_and_accelerates_on_the_original_wing_clock(self):
        for side,other,sign in (("right","left",1),("left","right",-1)):
            m = motion.Motion()
            for i in range(20):
                m.sample(side,i/30,velocity=sign*450)
            poses = [m.sample(other,(20+i)/30,velocity=-sign*450) for i in range(13)]
            self.assertEqual([p.bank.step*sign for p in poses[:-1]],list(range(6,-6,-1)))
            self.assertEqual(poses[-1].action,other)
            flight = [p.bank.flight for p in poses[:-1]]+[poses[-1]]
            self.assertEqual([f.cruise for f in flight],list(range(20,33)))
            slopes = [sign*f.lean for f in flight]
            self.assertGreater(slopes[0],7)
            self.assertLess(abs(slopes[6]),1)
            self.assertLess(slopes[-1],-9)
            self.assertEqual(slopes,sorted(slopes,reverse=True))
            self.assertLess(max(flight[6].airflow),3)
            self.assertGreater(min(flight[-1].airflow),10)

    def test_turn_yields_to_release_priority_and_reduced_motion(self):
        for action in ("idle","pending","magic","sleep","left","right"):
            for tick in (0,1,6,11):
                m = motion.Motion()
                m.sample("right",0)
                p = m.sample("left",1)
                self.assertEqual(m.next_delay(p,1.006),28)
                m.sample("left",1+tick/30)
                p = m.sample(action,1.005+tick/30,reduced=action in motion.FLIGHT)
                self.assertIsNone(p.bank)
                self.assertIsNone(m.turn_from)
                self.assertEqual(p.action,"turn" if action=="idle" else action)
                if action in motion.FLIGHT:
                    self.assertEqual(p,motion.Pose(action))

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_turn_has_distinct_front_views_and_clear_margins(self):
        native,preview = sprites.Painter(),sprites.Painter(False)
        self.assertEqual(len(set(native.turns)),10)
        for sign in (-1,1):
            for step in range(-6,7):
                for tick in (0,14,20,36):
                    f = motion.Pose("left",lean=sign*12,cruise=tick,airflow=(26,26,26))
                    p = motion.Pose("turn",bank=motion.Bank(step,sign,f))
                    a,b = native.frame(p),preview.frame(p)
                    self.assertEqual(a[3::4],b[3::4])
                    x,y,w,h = sprites.bounds(a,threshold=5)
                    self.assertTrue(x>0 and y>0 and x+w<192 and y+h<208,(step,sign,x,y,w,h))

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_flight_detail_matches_profile_linework(self):
        painter = sprites.Painter()
        # Compare opaque hair and eye strokes. Ignore background and antialias
        # coverage so that a wing crossing the crop cannot boost this score.
        def contrast(frame):
            differences = [(frame[j+1]-frame[k+1])**2
                           for y in range(53,99) for x in range(52,140)
                           for j in [(y*192+x)*4] for k in (j+4,j+768)
                           if min(frame[j+3],frame[k+3]) >= 250]
            return (sum(differences)/len(differences))**.5
        profile = sum(contrast(painter.original[s][0]) for s in motion.FLIGHT)/2
        for atlas in (painter.takeoffs, painter.turns, painter.approach):
            for frame in atlas:
                self.assertAlmostEqual(contrast(frame)/profile, 1., delta=.15)

    def test_landing_uses_the_visible_flight_then_rejoins_live_idle(self):
        for side in motion.FLIGHT:
            m = motion.Motion(eye_seed=31)
            m.sample(side,0)
            last = m.sample(side,.98,pointer=(112,34))
            first = m.sample("idle",1)
            self.assertEqual((first.action,first.source),("turn",last))
            self.assertEqual(m.next_delay(first,1.006),28)
            poses = [first]+[m.sample("idle",1+i/30) for i in range(1,24)]
            self.assertEqual([p.touchdown for p in poses],list(range(24)))
            self.assertTrue(all(p.source is None for p in poses[8:]))
            self.assertEqual([p.compression for p in poses[8:15]],[-4,-2,0,2,4,6,6])
            self.assertEqual([p.frame for p in poses[10:17]],[0,1,2,2,1,1,0])
            self.assertEqual(poses[10].wings,21)
            self.assertIsNone(poses[21].wings)
            idle = motion.Motion(eye_seed=32)
            idle.sample("idle",1)
            self.assertEqual(poses[-1]._replace(touchdown=None),idle.sample("idle",1+23/30))
            self.assertEqual(m.sample("idle",1.8),idle.sample("idle",1.8))
            self.assertIsNone(m.landing)

    def test_landing_can_skip_frames_or_be_interrupted_without_replay(self):
        for at in (0,4,8,13,21):
            for action in ("pending","magic","sleep","left","right","idle"):
                m = motion.Motion()
                m.sample("right",0)
                m.sample("idle",.04)
                t = .04+at/30
                self.assertEqual(m.sample("idle",t).touchdown,at)
                p = m.sample(action,t+.001,reduced=action=="idle")
                self.assertEqual(p.action,action)
                self.assertIsNone(p.touchdown)
                self.assertIsNone(m.landing)
                self.assertIsNone(m.sample(action,t+.035).touchdown)
        m = motion.Motion()
        m.config.landing_ms = 600
        m.sample("left",0)
        m.sample("idle",1)
        self.assertEqual(m.sample("idle",1.45).touchdown,18)
        self.assertIsNone(m.sample("idle",1.6).touchdown)

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_landing_approach_preserves_turn_and_interrupted_launch(self):
        p = sprites.Painter(False)
        for side in motion.FLIGHT:
            for stage in ("turn","launch","drag","reduced"):
                for i in (0,3,5,6,9,11):
                    m = motion.Motion()
                    m.sample("idle",0)
                    m.sample(side,1)
                    if stage=="turn":
                        m.sample(side,1.9)
                        side2 = "left" if side=="right" else "right"
                        m.sample(side2,2)
                        old = m.sample(side2,2+i/30)
                    elif stage=="launch":
                        old = m.sample(side,1+(6+i)/30)
                    else:
                        old = m.sample(side,2+i/30,reduced=stage=="reduced",pointer=(150,80))
                    t = m.previous+.01
                    poses = [m.sample("idle",t+j/30) for j in range(8)]
                    self.assertTrue(p.frame(poses[0])==p.frame(old))
                    for pose in poses:
                        x,y,w,h = sprites.bounds(p.frame(pose),threshold=6)
                        self.assertTrue(x>0 and y>0 and x+w<192 and y+h<208,(stage,i,pose))

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_landing_feet_plant_in_order_and_hold_during_recovery(self):
        native,preview = sprites.Painter(),sprites.Painter(False)
        m = motion.Motion()
        m.sample("right",0)
        feet = []
        for i in range(25):
            pose = m.sample("idle",1+i/30)
            b = preview.frame(pose)
            self.assertTrue(native.frame(pose)[3::4]==b[3::4])
            if i>=8:
                def shoe(x):
                    return max(y for y in range(180,208)
                               if max(b[(y*192+x)*4+3:(y*192+x+12)*4:4])>128)
                feet.append((shoe(83),shoe(96)))
        self.assertEqual(feet[:4],[(196,191),(198,194),(200,198),(200,199)])
        self.assertEqual(set(feet[4:]),{(200,200)})

    def test_landing_yields_to_pending_and_working(self):
        for action in ("pending", "magic"):
            animator = motion.Motion()
            animator.sample("left", 0)
            animator.sample("left", .2, velocity=-320)
            animator.sample("idle", .22)
            self.assertIsNotNone(animator.landing)
            pose = animator.sample(action, .25)
            self.assertIsNone(animator.landing)
            self.assertEqual(pose.action, action)
            self.assertEqual(animator.sample(action, .3, True), motion.Pose(pose.action))

    def test_drowsy_lids_lead_one_nod_and_preserve_the_idle_clocks(self):
        for start in (0.,8.,14.):
            m = motion.Motion(eye_seed=34)
            idle = motion.Motion(eye_seed=34)
            m.sample("idle",0)
            idle.sample("idle",0)
            looks = []
            for i in range(114):
                t = start+i/30
                p = m.sample("idle",t,sleep_in=motion.BEDTIME_SECONDS-i/30)
                base = idle.sample("idle",t)
                self.assertEqual(p._replace(drowsy=None,frame=base.frame,gaze=base.gaze),base)
                looks.append(p.drowsy or motion.Drowsy(0,0))
            self.assertEqual([k for k,_ in groupby(q.lid for q in looks)],
                             [*range(8),6,5,4,3,2,3,4,5,6,7,6,5,4,5,6,7])
            self.assertLessEqual(max(q.dip for q in looks[:75]),3)
            self.assertEqual(looks[78].lid,7)
            self.assertEqual(looks[88].dip,motion.DROWSY_DIP)
            self.assertLess(looks[99].dip,looks[-1].dip)
            yawn = m.sample("idle",start+3.8,sleep_in=motion.YAWN_START)
            self.assertEqual(yawn.drowsy,looks[-1])
            self.assertEqual(m.sample("sleep",start+motion.BEDTIME_SECONDS),motion.standing_sleep(0))

    def test_drowsy_skips_late_ticks_and_yields_to_attention_and_reduce_motion(self):
        for action in ("pending","magic","left","right","idle","sleep"):
            m = motion.Motion(eye_seed=34)
            m.sample("idle",0)
            self.assertIsNone(m.sample("idle",8,sleep_in=motion.BEDTIME_SECONDS+.2).drowsy)
            last = m.sample("idle",11,sleep_in=motion.YAWN_START+.84)
            self.assertEqual(last.drowsy,motion.Drowsy(7,24))
            p = m.sample(action,11.01,reduced=action=="idle")
            self.assertEqual(p.drowsy,motion.standing_sleep(0).drowsy if action=="sleep" else None)
            self.assertEqual(p.action,action)
            if action in ("pending","magic","left","right"):
                self.assertEqual(p.source,last)
            self.assertEqual(m.sample(action,11.1).drowsy,p.drowsy)
        self.assertEqual(m.sample("idle",12,True,sleep_in=.7),motion.Pose("idle"))

    def test_drowsy_hover_refocuses_without_restarting_the_idle_cycle(self):
        m = motion.Motion(eye_seed=34)
        m.sample("idle",0)
        for t in (2.8,3.78):
            self.assertEqual(m.sample("idle",t),m.sample("idle",t,sleep_in=motion.BEDTIME_SECONDS))
        low = m.sample("idle",8,sleep_in=motion.YAWN_START+.85)
        self.assertEqual(m.sample("idle",8.01).drowsy,low.drowsy)
        half = m.sample("idle",8.10).drowsy
        self.assertTrue(0<half.dip<low.drowsy.dip and 0<half.lid<low.drowsy.lid)
        clear = m.sample("idle",8.20)
        self.assertIsNone(clear.drowsy)
        self.assertEqual((clear.stance,clear.tail),(21,98))

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_drowsy_eyes_stay_registered_and_nod_keeps_feet_planted(self):
        native,preview = sprites.Painter(),sprites.Painter(False)
        for i in range(motion.BREATH_FRAMES):
            old = motion.Pose("idle",breath=i,hair=i,tail=i,wings=i)
            base = preview.frame(old)
            for lid in range(1,7):
                eyes = preview.frame(old._replace(drowsy=motion.Drowsy(lid,0)))
                self.assertTrue(eyes[3::4]==base[3::4])
                self.assertTrue(eyes!=base)
                self.assertTrue(eyes[:70*192*4]==base[:70*192*4])
                self.assertTrue(eyes[94*192*4:]==base[94*192*4:])
            for stance in (None,21):
                rest = old._replace(stance=stance)
                pose = rest._replace(drowsy=motion.Drowsy(7,24))
                b = preview.frame(pose)
                self.assertTrue(b[3::4]==native.frame(pose)[3::4])
                self.assertTrue(b[107*192*4:]==preview.frame(rest)[107*192*4:])
                x,y,w,h = sprites.bounds(b,threshold=6)
                self.assertTrue(x>0 and y>0 and x+w<192 and y+h<208)

    def test_yawn_mouth_opens_first_and_wingtips_settle_last(self):
        for offset in (3.8,11.8,57.6,597.6):
            m = motion.Motion(eye_seed=34)
            m.sample("idle",0)
            poses = [m.sample("idle",offset+i/30,sleep_in=motion.YAWN_START-i/30)
                     for i in range(72)]
            looks = [p.drowsy for p in poses]
            self.assertEqual({q.lid for q in looks},{7})
            self.assertEqual(looks[0],motion.Drowsy(7,13))
            self.assertEqual(looks[-1],motion.Drowsy(7,13,tilt=motion.YAWN_TILT))
            self.assertEqual(max(q.mouth for q in looks),12)
            self.assertEqual({q.stretch for q in looks},set(range(42)))
            intervals = [[i for i,q in enumerate(looks) if getattr(q,part)]
                         for part in ("mouth","stretch")]
            for edge in (0,-1):
                mouth,wing = [span[edge] for span in intervals]
                self.assertLess(mouth,wing)
            self.assertEqual(m.sample("idle",offset+motion.YAWN_SECONDS,
                                      sleep_in=motion.SETTLE_SECONDS),poses[-1])

    def test_yawn_leans_to_one_side_then_rests_without_bobbing(self):
        m = motion.Motion()
        m.sample("idle",0)
        looks = [m.sample("idle",10+i/30,sleep_in=motion.YAWN_START-i/30).drowsy
                 for i in range(72)]
        self.assertEqual({q.dip for q in looks},{13})
        tilt = [q.tilt for q in looks]
        self.assertEqual(tilt[:6],[0]*6)
        self.assertTrue(0<tilt[30]<motion.YAWN_TILT)
        self.assertTrue(all(0<=b-a<=2 for a,b in zip(tilt,tilt[1:])))
        self.assertEqual(tilt[-10:],[motion.YAWN_TILT]*10)
        self.assertEqual(m.sample("idle",12.4).drowsy,looks[-1])
        self.assertTrue(0<m.sample("idle",12.6).drowsy.tilt<tilt[-1])
        self.assertIsNone(m.sample("idle",12.7).drowsy)

    def test_yawn_can_be_interrupted_without_finishing_the_gesture(self):
        for action in ("pending","magic","left","right","idle"):
            m = motion.Motion()
            m.sample("idle",0)
            peak = m.sample("idle",9,sleep_in=motion.SETTLE_SECONDS+1.2)
            self.assertEqual(peak.drowsy.mouth,12)
            self.assertEqual(m.next_delay(peak,9.008),26)
            immediate = m.sample(action,9.01)
            if action=="idle":
                self.assertEqual(immediate.drowsy,peak.drowsy)
                mid = m.sample("idle",9.15)
                self.assertTrue(0<mid.drowsy.tilt<peak.drowsy.tilt)
                self.assertTrue(mid.drowsy.mouth<6 and mid.drowsy.stretch>peak.drowsy.stretch)
                self.assertIsNone(m.sample("idle",9.30).drowsy)
            else:
                self.assertEqual((immediate.action,immediate.source),(action,peak))
                self.assertIsNone(m.sample(action,9.08).drowsy)
            self.assertEqual(m.sample("idle",10,True,sleep_in=1.),motion.Pose("idle"))

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_yawn_leans_left_without_clipping_the_horns_in_either_stance(self):
        native,preview = sprites.Painter(),sprites.Painter(False)
        def head_center(frame):
            alpha = frame[35*768+3:68*768:4]
            return sum(i%192*a for i,a in enumerate(alpha))/sum(alpha)
        for stance in (None,21):
            for i in range(motion.BREATH_FRAMES):
                start = motion.Pose("idle",breath=i,hair=i,tail=i,wings=i,stance=stance,
                                    drowsy=motion.Drowsy(7,13))
                end = start._replace(drowsy=motion.Drowsy(7,13,tilt=motion.YAWN_TILT))
                frame = preview.frame(end)
                self.assertTrue(frame[3::4]==native.frame(end)[3::4])
                self.assertGreater(sprites.bounds(frame,threshold=6)[1],0)
                shift = head_center(preview.frame(start))-head_center(frame)
                self.assertTrue(4<shift<6,shift)

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_yawn_keeps_the_idle_clasp_and_chest_on_every_frame(self):
        native,preview = sprites.Painter(),sprites.Painter(False)
        def chest(frame):
            return b''.join(frame[4*(192*y+70):4*(192*y+117)] for y in range(103,144))
        for start in (3.8,11.8):
            m = motion.Motion(eye_seed=34)
            m.sample("idle",0)
            for i in range(72):
                pose = m.sample("idle",start+i/30,sleep_in=motion.YAWN_START-i/30)
                idle = pose._replace(drowsy=None)
                for painter in (native,preview):
                    actual = painter.frame(pose)
                    self.assertTrue(chest(actual)==chest(painter.frame(idle)),(start,i))
                if pose.drowsy.mouth==12:
                    closed = pose._replace(drowsy=pose.drowsy._replace(mouth=0))
                    self.assertTrue(actual[83*768:99*768]!=preview.frame(closed)[83*768:99*768])

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_yawn_wing_starts_from_any_idle_stretch_without_snapping(self):
        p = sprites.Painter(False)
        def edge(pair):
            return min(j%48 for j,a in enumerate(pair[0][0][3::4]) if a>100)
        spans = {id(pair):edge(pair) for pair in [*p.wings,*p.yawn_wings]}
        widest_idle = min(map(edge,p.wings))
        for start in range(192):
            widths = []
            for i in range(72):
                wings = motion._idle_wings(start+int(i*12/30))
                pose = motion._yawn_pose(motion.Pose("idle",wings=wings),i/30)
                pair = p._sleepy_wings(pose)
                widths.append(spans[id(pair)] if pair else 15)
            self.assertLess(min(widths),widest_idle)
            self.assertLessEqual(max(abs(a-b) for a,b in zip(widths,widths[1:])),1)

    def test_standing_settle_follows_both_yawns_and_keeps_the_deadline(self):
        self.assertAlmostEqual(motion.BEDTIME_SECONDS,3.8+2.4+2)
        stances = set()
        for start in (9.2,16.2,58.,598.):
            m = motion.Motion(eye_seed=34)
            m.sample("idle",0)
            end = start+motion.SETTLE_SECONDS
            yawning = m.sample("idle",start-.02,sleep_in=motion.SETTLE_SECONDS+.02)
            stances.add(yawning.stance)
            steps = [m.sample("idle",start+i/30,sleep_in=end-start-i/30) for i in range(60)]
            self.assertEqual(steps[0],yawning)
            self.assertTrue(all(p.drowsy.lid==7 and not p.drowsy.mouth for p in steps))
            self.assertTrue(all(p.source is None and not p.compression for p in steps))
            hands = [p.drowsy.hands for p in steps]
            self.assertEqual(hands[0],0)
            self.assertEqual(hands[-1],motion.SLEEP_HAND_STEPS)
            self.assertTrue(all(0<=b-a<=2 for a,b in zip(hands,hands[1:])))
            self.assertIsNone(steps[-1].stance)
            self.assertIsNone(steps[-1].wings)
            self.assertEqual(steps[-1]._replace(action="sleep"),m.sample("sleep",end))
            self.assertEqual(m.sample("sleep",end+6),motion.standing_sleep(6))
        self.assertTrue({None,motion.SHIFT_STEPS}<=stances)

    def test_standing_sleep_has_quiet_clocks_and_no_idle_glances(self):
        m = motion.Motion()
        poses = [m.sample("sleep",i/8) for i in range(97)]
        self.assertEqual(poses[0],poses[-1]._replace(sleep_mark=None))
        self.assertEqual({p.breath for p in poses},set(range(48)))
        self.assertEqual({p.hair for p in poses},set(range(96)))
        self.assertGreater(len({p.tail for p in poses}),5)
        self.assertEqual({p.drowsy.lid for p in poses},{7})
        self.assertTrue(all(not p.gaze and p.wings is None and p.stance is None for p in poses))
        self.assertEqual({p.drowsy.hands for p in poses},{motion.SLEEP_HAND_STEPS})
        self.assertEqual([p.sleep_mark for p in poses],
                         [None]+list(range(1,16))+list(range(16,24))*10+[16])
        self.assertEqual(m.next_delay(poses[-1],12.015),110)
        self.assertEqual(m.sample("sleep",3600.5),poses[4]._replace(sleep_mark=20))

    def test_standing_sleep_releases_hands_from_current_height(self):
        for remaining in (1.2,.8,None):
            m = motion.Motion()
            m.sample("idle",0)
            old = m.sample("sleep",6) if remaining is None else m.sample("idle",6,sleep_in=remaining)
            self.assertGreater(old.drowsy.hands,0)
            poses = [m.sample("idle",6.01+i/60) for i in range(121)]
            hands = [p.drowsy.hands if p.drowsy else 0 for p in poses]
            self.assertEqual(hands[0],old.drowsy.hands)
            self.assertEqual(hands[-1],0)
            self.assertTrue(all(0<=a-b<=4 for a,b in zip(hands,hands[1:])))

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_standing_sleep_uses_the_idle_costume_and_never_cuts_to_lying(self):
        native,preview = sprites.Painter(),sprites.Painter(False)
        for offset in (3,10):
            m = motion.Motion(eye_seed=34)
            m.sample("idle",0)
            before = None
            for i in range(61):
                t = offset+6.2+i/30
                pose = m.sample("idle",t,sleep_in=2-i/30) if i<60 else m.sample("sleep",t)
                frame = preview.frame(pose)
                self.assertTrue(frame[3::4]==native.frame(pose)[3::4])
                _,top,_,height = sprites.bounds(frame)
                self.assertEqual(top+height,sprites.SLEEP_BASE)
                self.assertLess(top,20)
                if before:
                    self.assertLessEqual(abs(top-sprites.bounds(before)[1]),2)
                before = frame
            self.assertTrue(frame==preview.original["sleep"][0])
        for i in range(96):
            pose = motion.standing_sleep(i/8)
            rest = pose._replace(action="idle",drowsy=None,sleep_mark=None)
            frame = preview.frame(pose)
            base = preview.frame(rest)
            # Compare against the approved low grip, then the original
            # garment. Only side locks, wings and the free plume may move.
            held = preview.frame(pose._replace(drowsy=pose.drowsy._replace(sleeping=False)))
            x0,y0,width,height = sprites.SLEEP_HANDS
            self.assertTrue(held[103*768:]!=base[103*768:],i)
            for row in range(103,y0+height):
                start = row*768
                self.assertTrue(held[start:start+x0*4]==base[start:start+x0*4],i)
                edge = start+(x0+width)*4
                self.assertTrue(held[edge:start+768]==base[edge:start+768],i)
            self.assertTrue(held[(y0+height)*768:]==base[(y0+height)*768:],i)
            for row in range(103,sprites.H):
                left,right = (60,132) if row<140 else (0,128)
                zone = slice(row*768+4*left,row*768+4*right)
                self.assertTrue(frame[zone]==held[zone],(i,row))
            self.assertTrue(frame[200*768:]==base[200*768:],i)
            self.assertTrue(frame[3::4]==native.frame(pose)[3::4])
            x,y,w,h = sprites.bounds(frame,threshold=6)
            self.assertTrue(x>0 and y>0 and x+w<192 and y+h<208,(i,x,y,w,h))

    def test_standing_sleep_chin_trails_breath_and_second_rise_is_smaller(self):
        poses = [motion.standing_sleep(i/8) for i in range(96)]
        self.assertTrue(all(p.drowsy.sleeping and not p.drowsy.stretch for p in poses))
        dips = [p.drowsy.dip for p in poses]
        self.assertEqual(dips[0],dips[48])
        self.assertLess(min(dips[:48]),min(dips[48:]))
        self.assertGreater(dips.index(min(dips)),.4*motion.BREATH_FRAMES)
        self.assertLess(max(abs(dips[i]-dips[i-1]) for i in range(96)),.35)

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_standing_sleep_flow_has_a_continuous_seam_and_small_wing_span(self):
        p = sprites.Painter(False)
        poses = [motion.standing_sleep(i/8)._replace(sleep_mark=None) for i in range(96)]
        frames = [p.frame(q) for q in poses]
        entry = poses[0]
        self.assertTrue(frames[0]==p.frame(entry._replace(drowsy=entry.drowsy._replace(sleeping=False))))
        # Outer contour at each wing, independent of the locks above it.
        for side in (range(17,60),range(174,131,-1)):
            edges = [next(x for x in side if any(f[(y*192+x)*4+3]>64 for y in range(111,139)))
                     for f in frames]
            self.assertIn(max(edges)-min(edges),range(1,4))
            self.assertLessEqual(max(abs(x-edges[i-1]) for i,x in enumerate(edges)),1)
        for x,y,w,h in ((72,0,48,24),(17,94,48,46),(127,94,48,46),(145,140,44,60)):
            alpha = [b''.join(f[(row*192+x)*4+3:(row*192+x+w)*4:4] for row in range(y,y+h))
                     for f in frames]
            travel = [sum(abs(a-b) for a,b in zip(band,alpha[i-1]))/255 for i,band in enumerate(alpha)]
            self.assertGreater(max(travel),4)
            self.assertLess(max(travel),30)
            self.assertLess(travel[0],8)
        # The chest repeats on the second breath. Its loose locks and
        # feathered tip should be on different parts of their own arcs.
        self.assertNotEqual(p.sleep_flow[24][0][0],p.sleep_flow[72][0][0])
        self.assertTrue(p.sleep_tails[24]!=p.sleep_tails[72])

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_standing_sleep_marks_are_clear_of_the_horns(self):
        painter = sprites.Painter(False)
        for i in range(1,97):
            pose = motion.standing_sleep(i/8)
            raw = painter.frame(pose._replace(sleep_mark=None))
            frame = painter.frame(pose)
            self.assertTrue(all(not a or a==b for a,b in zip(raw[3::4],frame[3::4])))
            self.assertTrue(raw!=frame,i)
        self.assertTrue(painter.frame(motion.Pose("sleep"))==painter.frame(motion.standing_sleep(0)))

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_standing_sleep_yields_to_attention_drag_hover_and_reduced_motion(self):
        painter = sprites.Painter()
        for remaining in (1.8,.9,.1,None):
            for action in ("pending","left","right","magic","idle"):
                m = motion.Motion()
                m.sample("idle",0)
                if remaining is None:
                    m.sample("sleep",6)
                    m.sample("sleep",9)
                else:
                    m.sample("idle",9,sleep_in=remaining)
                for j in range(1,6):
                    pose = m.sample(action,9+j/30)
                    waking = remaining is None and action in ("pending","magic")
                    self.assertEqual(pose.action,"idle" if waking else action)
                    if waking:
                        self.assertIsNotNone(pose.drowsy)
                    self.assertIsNone(pose.sleep_mark)
                    painter.frame(pose)
                self.assertEqual(m.sample("idle",11,True,sleep_in=1.),motion.Pose("idle"))
                self.assertEqual(m.sample("sleep",12,True),motion.Pose("sleep"))

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_sleep_contact_matches_idle_without_stretching(self):
        painter = sprites.Painter()
        animator = motion.Motion()
        for i, frame in enumerate(painter.original["sleep"]):
            pose = animator.sample("sleep", i/1.35)
            self.assertEqual((pose.lift, pose.compression, pose.lean), (0, 0, 0))
            x, y, w, h = sprites.bounds(frame)
            self.assertEqual(y+h, sprites.H-7)
            self.assertGreater(h,180)
            x, y, w, h = sprites.bounds(frame, threshold=8)
            self.assertTrue(x > 0 and y > 0 and x+w < sprites.W and y+h < sprites.H)

    @unittest.skipUnless(sys.platform == "win32", "Windows GDI+")
    def test_transforms_sample_original_pixels(self):
        painter = sprites.Painter()
        for pose in (motion.Pose("magic", lift=3),
                     motion.Pose("left", 0, 3, 1, -12),
                     motion.Pose("right", lean=12),
                     motion.Pose("turn", lift=-3),
                     motion.Pose("idle", 0, 0, 3, 12),
                     motion.Pose("sleep", 2, 0, 3)):
            original = painter.original[pose.action][pose.frame]
            transformed = painter.frame(pose)

            def pixels(frame):
                return set(zip(*(frame[channel::4] for channel in range(4))))

            self.assertEqual(len(transformed), len(original))
            self.assertNotEqual(transformed, original)
            self.assertLessEqual(pixels(transformed), pixels(original) | {(0, 0, 0, 0)})


if __name__ == "__main__":
    unittest.main()
