"""Animation-only cues. State, click routing and job ownership stay in the monitor."""
from bisect import bisect_right
from functools import lru_cache
from itertools import accumulate
import json

from type_b import peek, soft_notice, sprites

EDGE = dict(wait=141, held=141, success=78, failure=84, gold=105, arrive=24, depart=24)
QUESTION_PAUSE = .20
RESULT = {"completed": "success", "failed": "failure"}
GRACE = .20


@lru_cache(maxsize=1)
def celebration():
    data = json.loads((sprites.PEARL / "result-success.json").read_text(encoding="utf8"))
    return list(accumulate(data["delayMs"])), data["liftPx"]


def edge(side, kind, index):
    return sprites.clip(f"edge-{side}-{kind}", index, EDGE[kind])


def tick(elapsed):
    return max(0, int(30*elapsed+1e-6))


class Director:
    def __init__(self):
        self.result = self.cross = self.question = self.answer = None
        self.holding = False
        self.lift = 0
        self.reset_body = False
        self.landing_prompt = None
        self.notice_end = None

    def finish(self, outcome, now, dock, pose):
        # Very short jobs can disappear while the wrist is still extending.
        # In that case let the normal pickup reverse, never flash a full orb.
        ready = (dock.lift == peek.LIFT if dock else
                 pose and pose.action == "magic" and pose.breath is not None and
                 pose.cast is None and pose.release is None and pose.nod is None)
        if outcome in RESULT and ready and self.question is None and not self.cross:
            self.result = RESULT[outcome], now+GRACE

    def crossing(self, side, incoming, now, dock=None):
        self.result = self.question = self.answer = None
        self.notice_end = None
        self.landing_prompt = None
        start = round(peek.STEPS*dock.position) if dock else 0
        self.cross = side, "arrive" if incoming else "depart", now, start

    def travel(self, now, reduced, pending):
        if not self.cross:
            return None
        side, kind, start, reach = self.cross
        # Release B's grip before turning into the flight profile.
        elapsed = now-start
        if not (reduced or pending):
            if elapsed < reach/90:
                return sprites.peek_frames(side)[max(0, reach-int(90*elapsed))]
            frame = tick(elapsed-reach/90)
            if frame < EDGE[kind]:
                return edge(side, kind, frame)
        self.cross = None
        return None

    def standing(self, now, working, pending, reduced, moving, *, pose=None):
        airborne = self.lift > 0
        if not pending or reduced or moving:
            self.landing_prompt = None
        self.lift = 0
        if not self.result:
            return None
        kind, start = self.result
        elapsed = now-start
        # Start the actionable question immediately. The jumping body keeps
        # its authored trajectory through contact and the short knee bend.
        if kind == "success" and pending and not (moving or reduced) and elapsed >= 0:
            deadlines, lifts = celebration()
            ms = elapsed*1000+1e-6
            contact = deadlines[next(i for i in reversed(range(len(lifts))) if lifts[i]>0)]
            if (airborne or self.landing_prompt is not None or ms >= contact) and ms < contact+500:
                index = bisect_right(deadlines, ms)
                if self.landing_prompt is None:
                    self.landing_prompt = now
                self.lift = round(lifts[index])
                return sprites.clip("result-success", index, len(lifts))
        if not (pending or reduced or moving) and (not working or airborne):
            if elapsed < 0:
                return None
            if kind == "success":
                deadlines, lifts = celebration()
                index = bisect_right(deadlines, elapsed*1000+1e-6)
                if index < len(lifts):
                    self.lift = round(lifts[index])
                    return sprites.clip("result-success", index, len(lifts))
            elif tick(elapsed) < 240:
                return sprites.failure_frame(tick(elapsed), pose)
        # Do not play a second release after an authored return to idle.
        # A new turn during the brief grace interval simply keeps casting.
        self.reset_body = elapsed >= (2.45 if kind == "success" else .69)
        self.result = None
        return None

    def defer_question(self, now, notices, pending, blocked, reduced, *, docked=False):
        """Delay only the painted question. The monitor owns the live request."""
        if not pending or blocked or notices.failed:
            self.notice_end = None
            return False
        if notices.started is not None:
            duration = EDGE["gold"]/30 if docked else soft_notice.DURATION
            self.notice_end = notices.started + (soft_notice.REDUCED_DURATION if reduced else duration)
        elif self.notice_end is not None and now+1e-7 < self.notice_end:
            # The reminder was withdrawn (for example, the quota reset).
            self.notice_end = None
        if self.notice_end is not None and now+1e-7 < self.notice_end+QUESTION_PAUSE:
            return True
        self.notice_end = None
        return False

    def docked(self, dock, now, active, working, pending, reduced, notices, blocked, wall, *, rest=None):
        side = dock.side
        if rest and (working or pending or self.result or self.question is not None):
            rest.interrupt()
        deferred = self.defer_question(now, notices, pending, blocked, reduced, docked=True)
        if deferred:
            pending, working = False, True
        if self.result:
            kind, start = self.result
            i = tick(now-start)
            notices.started = None
            if not (working or pending or reduced) and i < EDGE[kind]:
                if now >= start:
                    dock.previous = now
                    return edge(side, kind, i), 1/30
                working = True
            else:
                self.result = None
                # Match the visible part of the arc to the original release.
                # A new job can reverse it, a pending request finishes it.
                fade, dim, fold, close = (14,28,40,61) if kind == "success" else (5,27,35,64)
                if i > fade:
                    dock.lift, dock.loop_start, dock.previous = 0., None, now
                    if i < close:
                        faded = min(1., (i-fade)/(dim-fade))
                        u = max(0., (i-fold)/(close-fold))
                        dock.release = peek.FADE + 6*faded + 11*u*u*(3-2*u)
        if pending or blocked:
            notices.started = None
        if reduced:
            self.question = self.answer = None
        if self.question is None:
            # Only a question during an existing cast keeps a ball. An
            # idle request must never start a new spell of its own.
            self.holding = pending and dock.lift >= 21
        question = "held" if self.holding else "wait"
        if self.question is not None:
            age = tick(now-self.question)
            if pending:
                self.answer = None
                index = age if age < 24 else 24+(age-24)%96
            else:
                if self.answer is None:
                    self.answer = now, age
                start, entry = self.answer
                out = tick(now-start)
                # A reply arriving during the opening retraces that opening.
                index = entry-out if entry < 24 else 120+out
            if 0 <= index < EDGE["wait"]:
                dock.previous = now
                return edge(side, question, index), 1/30
            self.question = self.answer = None
            dock.loop_start = None
            self.holding = False
        due = not (blocked or pending or deferred or self.result or notices.failed) and bool(notices.pending)
        cue = due or notices.started is not None
        casting = self.holding if pending else working or cue
        index, cast, interval = dock.playback(now, active or pending, casting, reduced)
        if pending and dock.position == 1 and (cast is None or dock.lift == peek.LIFT):
            if not reduced:
                self.question = now
            return edge(side, question, 24 if reduced else 0), .1 if reduced else 1/30
        if cue and dock.lift == peek.LIFT:
            if notices.started is None:
                notices.begin(wall, now)
            age = now-notices.started
            if tick(age) < (45 if reduced else EDGE["gold"]):
                return edge(side, "gold", 44 if reduced else tick(age)), .1 if reduced else 1/30
            notices.started = dock.loop_start = None
            cast = peek.LIFT
        if rest:
            if cast is not None:
                rest.interrupt()
            else:
                stage = rest.dock_stage(side, now, reduced)
                if rest.waiting:
                    return sprites.exhausted_frames(side)[index], interval
                if stage is not None:
                    return sprites.online_edge(side, index, stage), min(interval, 1/30)
        pixels = sprites.peek_frames(side)[index] if cast is None else sprites.peek_cast(side, cast)
        return pixels, interval
