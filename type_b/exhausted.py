"""A zero balance changes only the companion's resting pose."""
import math

from type_b import budget, motion

KEYS = ("five_hour", "weekly")
ONLINE_FRAMES = 78


def available(status, key, now):
    if key == "weekly" and status.get("weekly_unlimited") is True:
        return True
    value = status.get(key)
    return (budget.percent(value) and value > 0
            and (status.get(key+"_reset") or 0) > now)


def windows(status, now):
    """Only an actual resettable zero can start a wait. Never use daily targets."""
    scope, observed = status.get("scope"), status.get("observed")
    if (not scope or status.get("source") != "live" or status.get("error")
            or not observed or not 0 <= now-observed <= 120):
        return None
    return frozenset((scope, key, status[key+"_reset"]) for key in KEYS
                     if budget.percent(status.get(key)) and status[key] == 0
                     and (status.get(key+"_reset") or 0) > now
                     and not (key == "weekly" and status.get("weekly_unlimited")))


def idle_pose(seconds, reduced=False):
    if reduced:
        return motion.Pose("empty", 16)
    if seconds < 1:
        return motion.Pose("empty", max(0,int(seconds*16)))
    # A shallow inhale followed by a slightly longer exhale.
    cycle = (seconds-1) % 6
    u = cycle/2.5 if cycle < 2.5 else (6-cycle)/3.5
    return motion.Pose("empty", 16+round(31*math.sin(u*math.pi/2)))


class Rest:
    def __init__(self):
        self.active = self.dismissed = frozenset()
        self.scope = None
        self.required = set()
        self.interrupt()
        self.last = 0

    @property
    def waiting(self):
        return bool(self.active - self.dismissed)

    def observe(self, status, now):
        status = status or {}
        scope = status.get("scope")
        if self.scope != scope:
            self.scope = scope
            self.required.clear()
            self.active = self.dismissed = frozenset()
            self.interrupt()
        current = windows(status, now)
        if current is None:
            return
        # The service clears expired fields before the next live poll. A
        # timer reaching zero is not evidence that either balance refilled.
        seen = {k for k in KEYS if budget.percent(status.get(k)) or status.get(k+"_reset")
                or status.get(k+"_present") or status.get(k+"_unlimited")}
        if status.get("plan_type") == "plus":
            seen.update(KEYS)
        self.required.update(seen)
        if current:
            self.automatic = False
            if self.active:
                # Keep any other previously blocked, still unconfirmed limit.
                current |= frozenset(w for w in self.active
                                     if not any(v[1] == w[1] for v in current)
                                     and not available(status, w[1], now))
        elif self.active:
            if not all(available(status, k, now) for k in self.required):
                return
            self.automatic = self.waiting and self.start is not None
        self.active = current
        self.dismissed &= current

    def toggle(self, active, now):
        # A menu may be left open through a reset or a change of login.
        if active != self.active or not active:
            return False
        self.dismissed = active if self.waiting else frozenset()
        return True

    def interrupt(self):
        self.start = self.exit = self.origin = self.side = None
        self.automatic = False

    def dock_stage(self, side, now, reduced):
        if self.waiting:
            self.side, self.start, self.exit = side, now, None
            return None
        if self.automatic and self.side == side and not reduced:
            if self.exit is None:
                self.exit = now
            age = now-self.exit
            # A short blink and a single reflection, registered to each grip.
            for end, stage in ((.22,0),(.34,1),(.50,3),(.62,2),
                               (.72,4),(.82,5),(.94,6),(1.04,5),(1.14,4)):
                if age < end:
                    return stage
        self.interrupt()
        return None

    def sample(self, pose, now, reduced):
        if self.side:
            self.interrupt()
        if (pose.action != "idle" or pose.source is not None or pose.event
                or any(x is not None for x in (pose.cast, pose.release, pose.nod,
                       pose.notice, pose.takeoff, pose.touchdown, pose.drowsy, pose.bank))):
            self.interrupt()
            return pose
        if self.waiting:
            if self.start is None or self.exit is not None:
                self.start = now
                self.exit = None
                self.origin = pose
                self.last = 0
            elapsed = now-self.start
            if not reduced and elapsed < 16/30 and self.origin.breath is not None:
                return motion.Pose("empty-enter", step=int(elapsed*30), source=self.origin)
            result = idle_pose(elapsed-16/30, reduced)
            self.last = result.frame
            return result
        if self.start is not None and not reduced:
            if self.exit is None:
                self.exit = now
            elapsed = now-self.exit
            if self.automatic:
                if elapsed < .20 and self.last > 16:
                    return motion.Pose("empty", round(self.last-(self.last-16)*elapsed/.20))
                if elapsed < ONLINE_FRAMES/30:
                    return motion.Pose("online", int(elapsed*30))
                self.interrupt()
                return pose
            # Unwind from the actual breath phase, then lift the wing tips.
            if elapsed < .26 and self.last > 16:
                return motion.Pose("empty",round(self.last-(self.last-16)*elapsed/.26))
            t = elapsed-(.26 if self.last > 16 else 0)
            if t < .62:
                return motion.Pose("empty",round(min(16,self.last)*(1-t/.62)))
            if t < .80:
                return motion.Pose("idle",2 if t < .71 else 1,breath=0)
        self.interrupt()
        return pose
